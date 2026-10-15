from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import os

from dotenv import load_dotenv
from psycopg.rows import dict_row

from app.db import get_connection
from app.sync_engine import build_wecom_values
from app.wecom_client import (
    send_add_record,
    send_update_record,
)

load_dotenv(".env")

WEBHOOK = os.getenv(
    "WECOM_APC_CUSTOMERS_WEBHOOK_URL"
)

if not WEBHOOK:
    raise RuntimeError(
        "WECOM_APC_CUSTOMERS_WEBHOOK_URL is not configured"
    )


FIELD_MAP = {
    "apc_customer_id": "fabcde",
    "customer_name": "fMmuOe",
    "street_address": "ffALNa",
    "city": "ftBNU7",
    "state": "fm1DLF",
    "zip_code": "fPdN2T",
    "country": "fLptiO",
    "phone": "fFT0LE",
    "website": "fWyzm8",
    "source_query": "fRAXYt",
    "source_url": "f2S1EM",
    "collected_at": "fYBrKk",
    "entered_ai_screening": "fCLucw",
    "ai_lead_record_ids": "fT2xSQ",
}


FIELD_TYPES = {
    "apc_customer_id": "text",
    "customer_name": "text",
    "street_address": "text",
    "city": "text",
    "state": "text",
    "zip_code": "text",
    "country": "text",
    "phone": "phone",
    "website": "url",
    "source_query": "text",
    "source_url": "url",
    "collected_at": "date_time",
    "entered_ai_screening": "checkbox",
    "ai_lead_record_ids": "two_way_link_records",
}


def get_apc_rows(conn):
    with conn.cursor(
        row_factory=dict_row
    ) as cur:

        cur.execute("""
            SELECT
                id,
                source_external_id,
                customer_name,
                street_address,
                city,
                state,
                zip_code,
                country,
                phone,
                website,
                source_query,
                source_url,
                collected_at,
                wecom_record_id,
                entered_ai_screening,
                ai_lead_record_id
            FROM customer_candidates
            WHERE source = 'APC'
            ORDER BY id
        """)

        return cur.fetchall()


def make_payload(row):
    data = {
        "apc_customer_id":
            row["source_external_id"]
            or f"APC-{row['id']:06d}",

        "customer_name":
            row["customer_name"],

        "street_address":
            row["street_address"],

        "city":
            row["city"],

        "state":
            row["state"],

        "zip_code":
            row["zip_code"],

        "country":
            row["country"],

        "phone":
            row["phone"],

        "website":
            row["website"],

        "source_query":
            row["source_query"],

        "source_url":
            row["source_url"],

        "collected_at":
            row["collected_at"],

        "entered_ai_screening":
            bool(
                row["entered_ai_screening"]
            ),
    }

    if row["ai_lead_record_id"]:
        data["ai_lead_record_ids"] = [
            row["ai_lead_record_id"]
        ]

    clean_data = {
        key: value
        for key, value in data.items()
        if value is not None
    }

    return build_wecom_values(
        clean_data,
        {
            key: FIELD_MAP[key]
            for key in clean_data
        },
        {
            key: FIELD_TYPES[key]
            for key in clean_data
        },
    )


def main():
    with get_connection() as conn:

        rows = get_apc_rows(conn)

        print(
            f"APC rows: {len(rows)}"
        )

        for index, row in enumerate(
            rows,
            start=1,
        ):
            try:
                values = make_payload(row)

                if row["wecom_record_id"]:

                    send_update_record(
                        WEBHOOK,
                        row["wecom_record_id"],
                        values,
                    )

                    record_id = (
                        row["wecom_record_id"]
                    )

                    action = "Updated"

                else:

                    record_id = (
                        send_add_record(
                            WEBHOOK,
                            values,
                        )
                    )

                    action = "Inserted"

                with conn.cursor() as cur:
                    cur.execute("""
                        UPDATE customer_candidates
                        SET
                            wecom_record_id = %s,
                            updated_at = NOW()
                        WHERE id = %s
                    """, (
                        record_id,
                        row["id"],
                    ))

                conn.commit()

                print(
                    f"{action} "
                    f"{index}/{len(rows)} | "
                    f"{row['customer_name']} "
                    f"→ {record_id}"
                )

            except Exception as exc:
                conn.rollback()

                print(
                    f"FAILED "
                    f"{row['customer_name']}: "
                    f"{exc}"
                )


if __name__ == "__main__":
    main()
