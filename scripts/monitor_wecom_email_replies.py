from __future__ import annotations

import email
from email.header import decode_header, make_header
from email.utils import getaddresses, parsedate_to_datetime
import imaplib
import os
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from psycopg.rows import dict_row

from app.db import get_connection
from app.sync_engine import sync_lead_screening_results


load_dotenv()


def required(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"{name} is not configured")
    return value


def normalize_message_id(value):
    return (value or "").strip().strip("<>").lower()


def decode_subject(message):
    value = message.get("Subject", "")
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return value


def message_date(message):
    value = message.get("Date")
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except (TypeError, ValueError, OverflowError):
        return None


def fetch_headers(mailbox, folder, since_date):
    folder_argument = (
        f'"{folder.replace(chr(34), "")}"' if " " in folder else folder
    )
    status, _ = mailbox.select(folder_argument, readonly=True)
    if status != "OK":
        raise RuntimeError(f"Unable to open IMAP folder: {folder}")

    status, data = mailbox.search(None, "SINCE", since_date.strftime("%d-%b-%Y"))
    if status != "OK":
        raise RuntimeError(f"Unable to search IMAP folder: {folder}")

    messages = []
    for message_number in (data[0].split() if data and data[0] else []):
        status, parts = mailbox.fetch(
            message_number,
            "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID IN-REPLY-TO REFERENCES FROM TO DATE SUBJECT AUTO-SUBMITTED X-AUTOREPLY X-AUTORESPOND CONTENT-TYPE)])",
        )
        if status != "OK":
            continue
        raw = next(
            (part[1] for part in parts if isinstance(part, tuple)),
            None,
        )
        if raw:
            messages.append(email.message_from_bytes(raw))
    return messages


def load_trackable_leads(conn):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            WITH ranked AS (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY LOWER(BTRIM(contact_email))
                    ORDER BY id DESC
                ) AS email_rank
                FROM lead_screening_results
                WHERE ai_lead_tier IN ('S', 'A', 'B')
                  AND NULLIF(BTRIM(contact_email), '') IS NOT NULL
                  AND NOT EXISTS (
                      SELECT 1
                      FROM wecom_customer_snapshot AS customer
                      WHERE customer.normalized_customer_name = REGEXP_REPLACE(
                              LOWER(BTRIM(lead_screening_results.company_name)),
                              '[^[:alnum:]]+', '', 'g'
                            )
                  )
            )
            SELECT * FROM ranked WHERE email_rank = 1
            """
        )
        return cur.fetchall()


def main():
    from app.agent.outreach import record_headers, summary

    host = required("WECOM_MAIL_IMAP_HOST")
    port = int(os.getenv("WECOM_MAIL_IMAP_PORT", "993"))
    username = required("WECOM_MAIL_USERNAME")
    since_date = datetime.now(timezone.utc) - timedelta(
        days=int(os.getenv("WECOM_MAIL_LOOKBACK_DAYS", "90"))
    )
    with get_connection() as conn:
        # Keep every matching row: shared/ambiguous email addresses must be skipped.
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""SELECT id, contact_email FROM lead_screening_results
                WHERE NULLIF(BTRIM(contact_email), '') IS NOT NULL""")
            leads = cur.fetchall()
        mailbox = imaplib.IMAP4_SSL(host, port)
        try:
            mailbox.login(username, required("WECOM_MAIL_APP_PASSWORD"))
            sent = fetch_headers(mailbox, os.getenv("WECOM_MAIL_SENT_FOLDER", "Sent Messages"), since_date)
            inbox = fetch_headers(mailbox, os.getenv("WECOM_MAIL_INBOX_FOLDER", "INBOX"), since_date)
        finally:
            try:
                mailbox.logout()
            except Exception:
                pass
        changes = record_headers(conn, username, leads, sent, inbox)
        conn.commit()
        # Also retries previously pending/failed syncs; ledger replay never recounts mail.
        webhook = os.getenv("WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL")
        if webhook:
            sync_lead_screening_results(conn, webhook)
        stats = summary(conn)
    result = {
        **changes, **stats, "trackable_leads": len(leads),
        "crm_sync_count": changes["changed_leads"],
    }
    print(f"New sent matches: {changes['sent_matches']}")
    print(f"New replies needing review: {changes['reply_matches']}")
    print(f"Auto replies: {changes['auto_reply_matches']}; delivery notices: {changes['failure_matches']}")
    print(f"Confirmed human reply rate: {stats['replied']}/{stats['sent_without_known_bounce']} ({stats['reply_rate']}%)")
    print("Denominator: sent without known bounce, NOT confirmed delivered. No emails sent.")
    return result


if __name__ == "__main__":
    main()
