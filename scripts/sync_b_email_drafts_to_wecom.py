from __future__ import annotations

import os

from dotenv import load_dotenv
from psycopg.rows import dict_row
import requests

from app.db import get_connection
from app.mappings.lead_screening_results import (
    LEAD_SCREENING_FIELD_MAP,
    LEAD_SCREENING_FIELD_TYPES,
)
from app.sync_engine import build_wecom_values


load_dotenv()

SYNC_FIELDS = (
    "contact_name",
    "contact_email",
    "contact_phone",
    "company_website",
    "ai_outreach_email_subject",
    "ai_outreach_email_body",
    "outcome_notes",
)


def chunks(items, size):
    for index in range(0, len(items), size):
        yield items[index:index + size]


def main():
    webhook_url = os.environ["WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL"]
    field_map = {field: LEAD_SCREENING_FIELD_MAP[field] for field in SYNC_FIELDS}

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT result.*
                FROM lead_screening_results AS result
                WHERE result.ai_lead_tier = 'B'
                  AND result.wecom_record_id IS NOT NULL
                  AND NOT EXISTS (
                      SELECT 1 FROM wecom_customer_snapshot AS customer
                      WHERE customer.normalized_customer_name = REGEXP_REPLACE(
                          LOWER(BTRIM(result.company_name)),
                          '[^[:alnum:]]+', '', 'g'
                      )
                  )
                ORDER BY result.id
                """
            )
            rows = cur.fetchall()

        synced = 0
        for batch_number, batch in enumerate(chunks(rows, 10), start=1):
            payload = {
                "update_records": [
                    {
                        "record_id": row["wecom_record_id"],
                        "values": build_wecom_values(
                            row, field_map, LEAD_SCREENING_FIELD_TYPES
                        ),
                    }
                    for row in batch
                ]
            }
            response = requests.post(
                webhook_url,
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=30,
            )
            response.raise_for_status()
            result = response.json()
            if result.get("errcode") != 0:
                raise RuntimeError(
                    f"Batch {batch_number} failed: "
                    f"{result.get('errcode')} - {result.get('errmsg')}"
                )
            record_ids = [row["wecom_record_id"] for row in batch]
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE lead_screening_results
                    SET sync_status = 'synced', sync_error = NULL,
                        last_synced_at = CURRENT_TIMESTAMP
                    WHERE wecom_record_id = ANY(%s)
                    """,
                    (record_ids,),
                )
            conn.commit()
            synced += len(batch)
            print(f"Batch {batch_number}: synced {len(batch)} ({synced}/{len(rows)})")

    print(f"Synced {synced} B-tier email drafts to WeCom AI CRM")


if __name__ == "__main__":
    main()
