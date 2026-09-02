from __future__ import annotations

import argparse

from psycopg.rows import dict_row

from app.db import get_connection
from app.sync_engine import sync_lead_screening_results
import os
from dotenv import load_dotenv


load_dotenv()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--sync", action="store_true")
    args = parser.parse_args()

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT DISTINCT ON (result.id)
                       result.id, result.screening_id, result.company_name,
                       result.ai_lead_tier,
                       NULLIF(BTRIM(result.ai_outreach_email_body), '')
                           IS NOT NULL AS had_draft,
                       snapshot.customer_code
                FROM lead_screening_results AS result
                JOIN wecom_customer_snapshot AS snapshot
                  ON snapshot.normalized_customer_name = REGEXP_REPLACE(
                       LOWER(BTRIM(result.company_name)),
                       '[^[:alnum:]]+', '', 'g'
                     )
                ORDER BY result.id, snapshot.customer_code
                """
            )
            matches = cur.fetchall()

        for match in matches:
            print(
                f"{match['screening_id']} | {match['company_name']} | "
                f"Tier={match['ai_lead_tier']} | "
                f"draft={'clear' if match['had_draft'] else 'none'} | "
                f"CRM={match['customer_code']}"
            )

        if args.apply and matches:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE lead_screening_results AS result
                    SET crm_relationship = 'Existing / In Progress',
                        should_enter_crm = FALSE,
                        ai_outreach_email_subject = NULL,
                        ai_outreach_email_body = NULL,
                        sync_status = 'pending',
                        sync_error = NULL,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE EXISTS (
                        SELECT 1
                        FROM wecom_customer_snapshot AS snapshot
                        WHERE snapshot.normalized_customer_name = REGEXP_REPLACE(
                            LOWER(BTRIM(result.company_name)),
                            '[^[:alnum:]]+', '', 'g'
                        )
                    )
                    """
                )
            conn.commit()

            if args.sync:
                webhook_url = os.getenv(
                    "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL"
                )
                if not webhook_url:
                    raise RuntimeError(
                        "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL is not configured"
                    )
                sync_lead_screening_results(conn, webhook_url)

        print(f"{'Applied' if args.apply else 'Previewed'} {len(matches)} rows")


if __name__ == "__main__":
    main()
