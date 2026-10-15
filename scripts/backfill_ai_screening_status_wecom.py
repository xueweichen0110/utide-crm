from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import os

from dotenv import load_dotenv
from psycopg.rows import dict_row

from app.db import get_connection
from app.sync_engine import build_wecom_values
from app.wecom_client import send_update_record


load_dotenv(".env")

WEBHOOK = os.getenv(
    "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL"
)

if not WEBHOOK:
    raise RuntimeError(
        "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL "
        "is not configured"
    )


def main():

    with get_connection() as conn:

        with conn.cursor(
            row_factory=dict_row
        ) as cur:

            cur.execute("""
                SELECT
                    id,
                    screening_id,
                    company_name,
                    wecom_record_id,
                    ai_screening_status
                FROM lead_screening_results
                WHERE
                    wecom_record_id IS NOT NULL
                    AND ai_screening_status IS NOT NULL
                ORDER BY id
            """)

            rows = cur.fetchall()

        print(
            f"AI leads to sync: {len(rows)}"
        )

        success = 0
        failed = 0

        for row in rows:

            try:

                values = build_wecom_values(
                    {
                        "ai_screening_status":
                            row[
                                "ai_screening_status"
                            ]
                    },
                    {
                        "ai_screening_status":
                            "fn4sjM"
                    },
                    {
                        "ai_screening_status":
                            "single_select"
                    },
                )

                send_update_record(
                    WEBHOOK,
                    row["wecom_record_id"],
                    values,
                )

                success += 1

                print(
                    f"OK "
                    f"{row['screening_id']} | "
                    f"{row['company_name']} | "
                    f"{row['ai_screening_status']}"
                )

            except Exception as exc:

                failed += 1

                print(
                    f"FAILED "
                    f"{row['screening_id']} | "
                    f"{exc}"
                )

        print()
        print(
            f"Success: {success}"
        )
        print(
            f"Failed: {failed}"
        )


if __name__ == "__main__":
    main()
