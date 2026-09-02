from __future__ import annotations

import argparse
from datetime import date
import json
import unicodedata

from psycopg.types.json import Jsonb

from app.db import get_connection


def normalize_company_name(value):
    return "".join(
        character.casefold()
        for character in unicodedata.normalize("NFKC", value or "")
        if character.isalnum()
    )


def clean(value):
    text = str(value or "").strip()
    return None if not text or text == "59" else text


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("json_path")
    parser.add_argument("--snapshot-date", required=True)
    args = parser.parse_args()
    snapshot_date = date.fromisoformat(args.snapshot_date)

    with open(args.json_path, encoding="utf-8") as source:
        rows = json.load(source)

    valid_rows = []
    skipped = 0
    for row in rows:
        customer_code = clean(row.get("客户编号"))
        customer_name = clean(row.get("客户名称"))
        normalized_name = normalize_company_name(customer_name)
        if not customer_code or not customer_name or not normalized_name:
            skipped += 1
            continue
        valid_rows.append((row, customer_code, customer_name, normalized_name))

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM wecom_customer_snapshot WHERE snapshot_date <> %s",
                (snapshot_date,),
            )
            for row, code, name, normalized_name in valid_rows:
                cur.execute(
                    """
                    INSERT INTO wecom_customer_snapshot (
                        customer_code, customer_name, normalized_customer_name,
                        duplicate_flag, customer_type, country_region, source,
                        sales_owner, status, customer_rating, snapshot_date,
                        raw_data, imported_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, CURRENT_TIMESTAMP)
                    ON CONFLICT (customer_code) DO UPDATE SET
                        customer_name = EXCLUDED.customer_name,
                        normalized_customer_name = EXCLUDED.normalized_customer_name,
                        duplicate_flag = EXCLUDED.duplicate_flag,
                        customer_type = EXCLUDED.customer_type,
                        country_region = EXCLUDED.country_region,
                        source = EXCLUDED.source,
                        sales_owner = EXCLUDED.sales_owner,
                        status = EXCLUDED.status,
                        customer_rating = EXCLUDED.customer_rating,
                        snapshot_date = EXCLUDED.snapshot_date,
                        raw_data = EXCLUDED.raw_data,
                        imported_at = CURRENT_TIMESTAMP
                    """,
                    (
                        code, name, normalized_name,
                        clean(row.get("客户名称-是否重复")),
                        clean(row.get("客户类型")),
                        clean(row.get("国家|地区")),
                        clean(row.get("客户来源")),
                        clean(row.get("销售")),
                        clean(row.get("状态")),
                        clean(row.get("客户评级")),
                        snapshot_date, Jsonb(row),
                    ),
                )
        conn.commit()

    print(f"Imported {len(valid_rows)} customers; skipped {skipped} blank rows")


if __name__ == "__main__":
    main()
