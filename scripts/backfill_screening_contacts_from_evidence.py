from __future__ import annotations

import argparse
import re

from psycopg.rows import dict_row

from app.db import get_connection


EMAIL_RE = re.compile(
    r"(?<![\w.+-])([A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})(?![\w.-])",
    re.IGNORECASE,
)
PHONE_RE = re.compile(
    r"(?<![\w-])((?:\+\d{1,3}[\s.-]?)?"
    r"(?:\(\d{2,4}\)|\d{2,4})[\s.-]"
    r"\d{3,4}[\s.-]\d{3,6})(?![\w-])"
)
WHATSAPP_RE = re.compile(
    r"(?i:whats\s*app|wa)\s*(?:number|contact|phone)?\s*[:：-]?\s*"
    r"(\+?\d[\d\s().-]{6,}\d)"
)
LINKEDIN_RE = re.compile(
    r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/[^\s,;)>\]}]+",
    re.IGNORECASE,
)
NAME_PATTERNS = (
    re.compile(
        r"(?i:point of contact(?: listed)?|study contact|contacts?)\s*:?\s*"
        r"((?:Dr\.\s+)?[A-Z][A-Za-z.'-]+(?:\s+[A-Z][A-Za-z.'-]+){1,4})",
    ),
    re.compile(
        r"(?i:named contacts?)\s+"
        r"((?:Dr\.\s+)?[A-Z][A-Za-z.'-]+(?:\s+[A-Z][A-Za-z.'-]+){1,4})",
    ),
)


def extract_contact(evidence):
    text = evidence or ""
    email_match = EMAIL_RE.search(text)
    phone_match = PHONE_RE.search(text)
    whatsapp_match = WHATSAPP_RE.search(text)
    linkedin_match = LINKEDIN_RE.search(text)
    name = ""
    for pattern in NAME_PATTERNS:
        match = pattern.search(text)
        if match:
            name = match.group(1).strip().rstrip(",")
            break
    phone = phone_match.group(1).strip().rstrip(".,;:") if phone_match else ""
    return {
        "contact_name": name,
        "contact_email": email_match.group(1) if email_match else "",
        "contact_phone": phone,
        "contact_whatsapp": (
            whatsapp_match.group(1).strip().rstrip(".,;:")
            if whatsapp_match else ""
        ),
        "linkedin_url": (
            linkedin_match.group(0).rstrip(".,;:")
            if linkedin_match else ""
        ),
    }


def main():
    parser = argparse.ArgumentParser(
        description="Backfill blank contact fields from AI evidence."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write changes. Without this flag, only print a preview.",
    )
    args = parser.parse_args()

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT id, screening_id, company_name, ai_evidence,
                       contact_name, contact_email, contact_phone,
                       contact_whatsapp, linkedin_url
                FROM lead_screening_results
                WHERE ai_evidence IS NOT NULL
                  AND (
                        NULLIF(BTRIM(contact_name), '') IS NULL
                        OR NULLIF(BTRIM(contact_email), '') IS NULL
                        OR NULLIF(BTRIM(contact_phone), '') IS NULL
                        OR NULLIF(BTRIM(contact_whatsapp), '') IS NULL
                        OR NULLIF(BTRIM(linkedin_url), '') IS NULL
                  )
                ORDER BY id
                """
            )
            rows = cur.fetchall()

        changes = []
        for row in rows:
            extracted = extract_contact(row["ai_evidence"])
            values = {
                field: row.get(field) or extracted[field]
                for field in (
                    "contact_name", "contact_email", "contact_phone",
                    "contact_whatsapp", "linkedin_url",
                )
            }
            if all(values[field] == (row.get(field) or "") for field in values):
                continue
            changes.append((row, values))

        for row, values in changes:
            print(
                f"{row['screening_id']} | {row['company_name']} | "
                f"name={values['contact_name'] or '-'} | "
                f"email={values['contact_email'] or '-'} | "
                f"phone={values['contact_phone'] or '-'}"
                f" | whatsapp={values['contact_whatsapp'] or '-'}"
                f" | linkedin={values['linkedin_url'] or '-'}"
            )

        if args.apply and changes:
            with conn.cursor() as cur:
                for row, values in changes:
                    cur.execute(
                        """
                        UPDATE lead_screening_results
                        SET contact_name = %s,
                            contact_email = %s,
                            contact_phone = %s,
                            contact_whatsapp = %s,
                            linkedin_url = %s,
                            sync_status = 'pending',
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = %s
                        """,
                        (
                            values["contact_name"] or None,
                            values["contact_email"] or None,
                            values["contact_phone"] or None,
                            values["contact_whatsapp"] or None,
                            values["linkedin_url"] or None,
                            row["id"],
                        ),
                    )
            conn.commit()

        print(f"{'Applied' if args.apply else 'Previewed'} {len(changes)} rows")


if __name__ == "__main__":
    main()
