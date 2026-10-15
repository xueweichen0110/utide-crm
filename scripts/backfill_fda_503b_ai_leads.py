from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
import os
from collections import defaultdict

from dotenv import load_dotenv
from psycopg.rows import dict_row

from app.db import get_connection
from app.sync_engine import build_wecom_values
from app.wecom_client import send_update_record


FIELD_MAP = {
    "contact_name": "fMzwKj",
    "contact_phone": "fFsimI",
    "address": "faRmYD",
}

FIELD_TYPES = {
    "contact_name": "text",
    "contact_phone": "phone",
    "address": "text",
}


def clean(value):
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def make_address(city, state):
    parts = [clean(city), clean(state)]
    return ", ".join(x for x in parts if x) or None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    load_dotenv(".env")

    webhook = os.getenv(
        "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL"
    )

    if not webhook:
        raise RuntimeError(
            "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL "
            "is not configured"
        )

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:

            cur.execute("""
                SELECT
                    f.id AS fda_id,
                    f.facility_name,
                    f.contact_name AS fda_contact_name,
                    f.contact_phone AS fda_contact_phone,
                    f.city,
                    f.state,
                    f.source_url,
                    f.ai_lead_record_id,

                    l.id AS lead_id,
                    l.screening_id,
                    l.company_name,
                    l.source AS lead_source,
                    l.contact_name AS lead_contact_name,
                    l.contact_phone AS lead_contact_phone,
                    l.company_address AS lead_company_address,
                    l.contact_source_url
                FROM fda_503b_facilities f
                JOIN lead_screening_results l
                  ON l.wecom_record_id = f.ai_lead_record_id
                WHERE
                    f.entered_ai_screening = TRUE
                    AND f.ai_lead_record_id IS NOT NULL
                ORDER BY f.id
            """)

            rows = cur.fetchall()

        # 同一AI客户可能关联多个FDA facility
        grouped = defaultdict(list)

        for row in rows:
            grouped[row["ai_lead_record_id"]].append(row)

        jobs = []

        for lead_record_id, facilities in grouped.items():
            first = facilities[0]

            updates = {}

            # 只填空值，不覆盖AI客户已有数据
            if not clean(first["lead_contact_name"]):
                for f in facilities:
                    value = clean(f["fda_contact_name"])
                    if value:
                        updates["contact_name"] = value
                        break

            if not clean(first["lead_contact_phone"]):
                for f in facilities:
                    value = clean(f["fda_contact_phone"])
                    if value:
                        updates["contact_phone"] = value
                        break

            if not clean(first["lead_company_address"]):
                for f in facilities:
                    value = make_address(
                        f["city"],
                        f["state"],
                    )
                    if value:
                        updates["address"] = value
                        break

            if updates:
                jobs.append(
                    {
                        "lead_record_id": lead_record_id,
                        "lead_id": first["lead_id"],
                        "screening_id": first["screening_id"],
                        "company_name": first["company_name"],
                        "lead_source": first["lead_source"],
                        "updates": updates,
                        "source_url": first["source_url"],
                    }
                )

        if args.limit is not None:
            jobs = jobs[:args.limit]

        print(f"AI leads requiring backfill: {len(jobs)}")
        print(
            f"Mode: {'APPLY' if args.apply else 'DRY RUN'}"
        )
        print()

        for job in jobs:

            print(
                f"{job['screening_id']} | "
                f"{job['company_name']} | "
                f"{job['lead_source']}"
            )

            for key, value in job["updates"].items():
                print(f"  {key}: {value}")

            if not args.apply:
                continue

            values = build_wecom_values(
                job["updates"],
                FIELD_MAP,
                FIELD_TYPES,
            )

            # 先更新企微；成功后才更新 PostgreSQL
            send_update_record(
                webhook,
                job["lead_record_id"],
                values,
            )

            db_sets = []
            db_values = []

            if "contact_name" in job["updates"]:
                db_sets.append("contact_name = %s")
                db_values.append(
                    job["updates"]["contact_name"]
                )

            if "contact_phone" in job["updates"]:
                db_sets.append("contact_phone = %s")
                db_values.append(
                    job["updates"]["contact_phone"]
                )

            if "address" in job["updates"]:
                db_sets.append("company_address = %s")
                db_values.append(
                    job["updates"]["address"]
                )

            # 仅当还没有来源URL时，记录FDA来源
            db_sets.append("""
                contact_source_url =
                    COALESCE(contact_source_url, %s)
            """)
            db_values.append(job["source_url"])

            db_sets.append("updated_at = now()")

            db_values.append(job["lead_id"])

            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    UPDATE lead_screening_results
                    SET {", ".join(db_sets)}
                    WHERE id = %s
                    """,
                    db_values,
                )

            conn.commit()

            print("  SUCCESS")

        print()
        print("Done.")


if __name__ == "__main__":
    main()
