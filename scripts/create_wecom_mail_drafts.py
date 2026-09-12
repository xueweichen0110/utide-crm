from __future__ import annotations

import argparse
from email.message import EmailMessage
from html import escape
import imaplib
import os
from pathlib import Path

from dotenv import load_dotenv
from psycopg.rows import dict_row

from app.db import get_connection


load_dotenv()


def required(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"{name} is not configured")
    return value


def load_safe_drafts(conn, screening_ids):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT result.*
            FROM lead_screening_results AS result
            WHERE result.screening_id = ANY(%s)
              AND result.ai_lead_tier IN ('S', 'A', 'B')
              AND NOT result.do_not_contact
              AND result.email_send_count = 0
              AND result.contacted_at IS NULL
              AND result.outbound_email_message_id IS NULL
              AND result.email_delivery_status NOT IN ('bounced', 'delivered')
              AND result.email_reply_status NOT IN ('failure_notice','human_reply','positive','negative')
              AND result.crm_customer_record_id IS NULL
              AND NOT EXISTS (
                  SELECT 1 FROM customers AS existing
                  WHERE REGEXP_REPLACE(LOWER(BTRIM(existing.customer_name)), '[^[:alnum:]]+', '', 'g')
                      = REGEXP_REPLACE(LOWER(BTRIM(result.company_name)), '[^[:alnum:]]+', '', 'g')
              )
              AND NOT EXISTS (
                  SELECT 1 FROM lead_screening_results AS other
                  WHERE (LOWER(BTRIM(other.contact_email)) = LOWER(BTRIM(result.contact_email))
                    OR REGEXP_REPLACE(LOWER(BTRIM(other.company_name)), '[^[:alnum:]]+', '', 'g')
                       = REGEXP_REPLACE(LOWER(BTRIM(result.company_name)), '[^[:alnum:]]+', '', 'g'))
                    AND (other.do_not_contact OR other.contacted_at IS NOT NULL
                         OR other.outbound_email_message_id IS NOT NULL OR other.email_send_count > 0)
              )
              AND NULLIF(BTRIM(result.contact_email), '') IS NOT NULL
              AND NULLIF(BTRIM(result.ai_outreach_email_subject), '') IS NOT NULL
              AND NULLIF(BTRIM(result.ai_outreach_email_body), '') IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1
                  FROM wecom_customer_snapshot AS customer
                  WHERE customer.normalized_customer_name = REGEXP_REPLACE(
                      LOWER(BTRIM(result.company_name)),
                      '[^[:alnum:]]+', '', 'g'
                  )
              )
            ORDER BY result.id
            """,
            (screening_ids,),
        )
        return cur.fetchall()


def load_signature():
    actor = os.getenv('WECOM_MAIL_NAMED_ACCOUNT')
    if actor:
        from app.agent.mail_setup import signature_pair
        signature = signature_pair(actor)
        if signature:
            return signature
    signature_dir = Path(os.getenv("WECOM_MAIL_SIGNATURE_DIR", "data"))
    plain_path = signature_dir / "wecom_email_signature.txt"
    html_path = signature_dir / "wecom_email_signature.html"
    if not plain_path.exists() or not html_path.exists():
        raise RuntimeError(
            "Email signature is not imported. Run "
            "scripts/import_wecom_email_signature.py first."
        )
    return (
        plain_path.read_text(encoding="utf-8").strip(),
        html_path.read_text(encoding="utf-8").strip(),
    )


def body_as_html(body):
    return "".join(
        f"<p>{escape(paragraph).replace(chr(10), '<br>')}</p>"
        for paragraph in body.split("\n\n")
        if paragraph.strip()
    )


def draft_exists(mailbox, folder, screening_id):
    status, _ = mailbox.select(f'"{folder}"', readonly=True)
    if status != "OK":
        raise RuntimeError(f"Unable to open IMAP folder: {folder}")
    status, data = mailbox.search(None, "ALL")
    if status != "OK":
        raise RuntimeError(f"Unable to search IMAP folder: {folder}")
    for message_number in (data[0].split() if data and data[0] else []):
        status, parts = mailbox.fetch(
            message_number,
            "(BODY.PEEK[HEADER.FIELDS (X-UTIDE-SCREENING-ID)])",
        )
        if status != "OK":
            continue
        raw = next((part[1] for part in parts if isinstance(part, tuple)), b"")
        if raw:
            from email import message_from_bytes

            message = message_from_bytes(raw)
            if message.get("X-Utide-Screening-ID") == screening_id:
                return True
    return False


def main():
    parser = argparse.ArgumentParser(
        description="Create review-only WeCom Mail drafts. Never sends mail."
    )
    parser.add_argument("--ids", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    screening_ids = [item.strip() for item in args.ids.split(",") if item.strip()]

    with get_connection() as conn:
        drafts = load_safe_drafts(conn, screening_ids)

    found_ids = {draft["screening_id"] for draft in drafts}
    if os.getenv('WECOM_MAIL_NAMED_ACCOUNT'):
        for draft in drafts:
            if 'selah' in (draft.get('ai_outreach_email_body') or '').lower():
                raise RuntimeError('邮件正文仍包含其他发件人身份（Selah），请先定制本人正文后再创建草稿。')
    # Reject a batch containing multiple rows for the same company or address.
    import re
    company_keys = [re.sub(r'[^\w]', '', d['company_name'].casefold()) for d in drafts]
    emails = [d['contact_email'].strip().lower() for d in drafts]
    if len(set(company_keys)) != len(company_keys) or len(set(emails)) != len(emails):
        raise RuntimeError('Duplicate company/email in draft batch; resolve before retrying.')
    missing = sorted(set(screening_ids) - found_ids)
    if missing:
        raise RuntimeError(
            "Draft safety check failed for: " + ", ".join(missing)
        )

    for draft in drafts:
        print(
            f"{draft['screening_id']} | {draft['ai_lead_tier']} | "
            f"{draft['company_name']} | {draft['contact_email']} | "
            f"{draft['ai_outreach_email_subject']}"
        )

    if not args.apply:
        print(f"Previewed {len(drafts)} drafts; nothing was written")
        return

    host = required("WECOM_MAIL_IMAP_HOST")
    port = int(os.getenv("WECOM_MAIL_IMAP_PORT", "993"))
    username = required("WECOM_MAIL_USERNAME")
    password = required("WECOM_MAIL_APP_PASSWORD")
    folder = os.getenv("WECOM_MAIL_DRAFTS_FOLDER", "Drafts")
    signature_plain, signature_html = load_signature()

    created = 0
    mailbox = imaplib.IMAP4_SSL(host, port)
    try:
        mailbox.login(username, password)
        for draft in drafts:
            if draft_exists(mailbox, folder, draft["screening_id"]):
                print(f"Skipped existing draft {draft['screening_id']}")
                continue
            message = EmailMessage()
            message["From"] = username
            message["To"] = draft["contact_email"]
            message["Subject"] = draft["ai_outreach_email_subject"]
            message["X-Utide-Screening-ID"] = draft["screening_id"]
            message.set_content(
                f"{draft['ai_outreach_email_body'].rstrip()}\n\n{signature_plain}"
            )
            message.add_alternative(
                body_as_html(draft["ai_outreach_email_body"])
                + signature_html,
                subtype="html",
            )
            status, response = mailbox.append(
                folder, "(\\Draft)", None, message.as_bytes()
            )
            if status != "OK":
                raise RuntimeError(
                    f"Unable to create draft {draft['screening_id']}: {response}"
                )
            created += 1
    finally:
        try:
            mailbox.logout()
        except Exception:
            pass

    print(f"Created {created} review-only drafts; sent 0 emails")


if __name__ == "__main__":
    main()
