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
            "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID IN-REPLY-TO REFERENCES FROM TO DATE SUBJECT)])",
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
    host = required("WECOM_MAIL_IMAP_HOST")
    port = int(os.getenv("WECOM_MAIL_IMAP_PORT", "993"))
    username = required("WECOM_MAIL_USERNAME")
    password = required("WECOM_MAIL_APP_PASSWORD")
    sent_folder = os.getenv("WECOM_MAIL_SENT_FOLDER", "Sent Messages")
    inbox_folder = os.getenv("WECOM_MAIL_INBOX_FOLDER", "INBOX")
    lookback_days = int(os.getenv("WECOM_MAIL_LOOKBACK_DAYS", "90"))
    since_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)

    with get_connection() as conn:
        leads = load_trackable_leads(conn)
        leads_by_email = {
            lead["contact_email"].strip().lower(): lead for lead in leads
        }

        mailbox = imaplib.IMAP4_SSL(host, port)
        try:
            mailbox.login(username, password)
            sent_messages = fetch_headers(mailbox, sent_folder, since_date)
            inbox_messages = fetch_headers(mailbox, inbox_folder, since_date)
        finally:
            try:
                mailbox.logout()
            except Exception:
                pass

        sent_candidates = {}
        for message in sent_messages:
            recipients = {
                address.strip().lower()
                for _, address in getaddresses(message.get_all("To", []))
                if address
            }
            message_id = normalize_message_id(message.get("Message-ID"))
            sent_at = message_date(message)
            if not message_id or not sent_at:
                continue
            for address in recipients & leads_by_email.keys():
                lead = leads_by_email[address]
                candidate = sent_candidates.get(lead["id"])
                if candidate is None or sent_at > candidate[1]:
                    sent_candidates[lead["id"]] = (message_id, sent_at)

        sent_matches = 0
        with conn.cursor() as cur:
            for lead_id, (message_id, sent_at) in sent_candidates.items():
                cur.execute(
                    """
                    UPDATE lead_screening_results
                    SET outbound_email_message_id = %s,
                        contacted_at = COALESCE(contacted_at, %s),
                        outreach_status = CASE
                            WHEN outreach_status = 'replied' THEN outreach_status
                            ELSE 'contacted'
                        END,
                        outreach_channel = 'email',
                        email_last_checked_at = CURRENT_TIMESTAMP,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = %s
                      AND (
                            outbound_email_message_id IS DISTINCT FROM %s
                            OR contacted_at IS NULL
                            OR outreach_channel IS DISTINCT FROM 'email'
                            OR outreach_status NOT IN ('contacted', 'replied')
                      )
                    """,
                    (message_id, sent_at, lead_id, message_id),
                )
                sent_matches += cur.rowcount

        outbound = {
            normalize_message_id(lead.get("outbound_email_message_id")): lead
            for lead in leads
            if lead.get("outbound_email_message_id")
        }
        # Include newly matched sent messages without another database query.
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT * FROM lead_screening_results
                WHERE outbound_email_message_id IS NOT NULL
                  AND ai_lead_tier IN ('S', 'A', 'B')
                """
            )
            outbound = {
                normalize_message_id(row["outbound_email_message_id"]): row
                for row in cur.fetchall()
            }

        reply_candidates = {}
        for message in inbox_messages:
            references = {
                normalize_message_id(value)
                for value in (
                    (message.get("References") or "").split()
                    + (message.get("In-Reply-To") or "").split()
                )
                if normalize_message_id(value)
            }
            reply_id = normalize_message_id(message.get("Message-ID"))
            replied_at = message_date(message) or datetime.now(timezone.utc)
            if not reply_id:
                continue
            for original_id in references & outbound.keys():
                lead = outbound[original_id]
                candidate = reply_candidates.get(lead["id"])
                if candidate is None or replied_at > candidate[1]:
                    reply_candidates[lead["id"]] = (reply_id, replied_at)

        reply_matches = 0
        with conn.cursor() as cur:
            for lead_id, (reply_id, replied_at) in reply_candidates.items():
                cur.execute(
                    """
                    UPDATE lead_screening_results
                    SET reply_email_message_id = %s,
                        responded_at = COALESCE(responded_at, %s),
                        outreach_status = 'replied',
                        email_last_checked_at = CURRENT_TIMESTAMP,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = %s
                      AND (
                            reply_email_message_id IS DISTINCT FROM %s
                            OR responded_at IS NULL
                            OR outreach_status IS DISTINCT FROM 'replied'
                      )
                    """,
                    (reply_id, replied_at, lead_id, reply_id),
                )
                reply_matches += cur.rowcount

            cur.execute(
                """
                UPDATE lead_screening_results
                SET email_last_checked_at = CURRENT_TIMESTAMP
                WHERE ai_lead_tier IN ('S', 'A', 'B')
                  AND NULLIF(BTRIM(contact_email), '') IS NOT NULL
                """
            )
        conn.commit()

        crm_sync_count = 0
        if sent_matches or reply_matches:
            webhook_url = required("WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL")
            crm_sync_count = sent_matches + reply_matches
            sync_lead_screening_results(conn, webhook_url)

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*) FILTER (
                        WHERE outbound_email_message_id IS NOT NULL
                    ) AS sent,
                    COUNT(*) FILTER (
                        WHERE reply_email_message_id IS NOT NULL
                    ) AS replied,
                    ROUND(
                        100.0 * COUNT(*) FILTER (
                            WHERE reply_email_message_id IS NOT NULL
                        ) / NULLIF(COUNT(*) FILTER (
                            WHERE outbound_email_message_id IS NOT NULL
                        ), 0),
                        1
                    ) AS reply_rate
                FROM lead_screening_results
                WHERE ai_lead_tier IN ('S', 'A', 'B')
                """
            )
            sent, replied, reply_rate = cur.fetchone()

    print(f"Trackable S/A leads: {len(leads)}")
    print(f"Sent-message matches this run: {sent_matches}")
    print(f"Reply matches this run: {reply_matches}")
    print(f"CRM status changes queued for sync: {crm_sync_count}")
    print(f"Reply rate: {replied}/{sent} ({reply_rate or 0}%)")
    return {
        "trackable_leads": len(leads),
        "sent_matches": sent_matches,
        "reply_matches": reply_matches,
        "crm_sync_count": crm_sync_count,
        "sent": sent,
        "replied": replied,
        "reply_rate": float(reply_rate or 0),
    }


if __name__ == "__main__":
    main()
