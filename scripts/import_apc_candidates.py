from __future__ import annotations

import argparse
import csv
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.db import get_connection


DEFAULT_CSV = PROJECT_ROOT / "data" / "apc_houston_poc.csv"
SCHEMA_FILE = PROJECT_ROOT / "sql" / "005_create_customer_candidates.sql"

UPSERT_SQL = """
    INSERT INTO customer_candidates (
        source, source_external_id, customer_name, street_address,
        city, state, zip_code, country, phone, website, latitude,
        longitude, distance, source_query, source_url, collected_at
    ) VALUES (
        %(source)s, %(source_external_id)s, %(customer_name)s,
        %(street_address)s, %(city)s, %(state)s, %(zip_code)s,
        %(country)s, %(phone)s, %(website)s, %(latitude)s,
        %(longitude)s, %(distance)s, %(source_query)s, %(source_url)s,
        %(collected_at)s
    )
    ON CONFLICT (source, source_external_id) DO UPDATE SET
        customer_name = EXCLUDED.customer_name,
        street_address = EXCLUDED.street_address,
        city = EXCLUDED.city,
        state = EXCLUDED.state,
        zip_code = EXCLUDED.zip_code,
        country = EXCLUDED.country,
        phone = EXCLUDED.phone,
        website = EXCLUDED.website,
        latitude = EXCLUDED.latitude,
        longitude = EXCLUDED.longitude,
        distance = EXCLUDED.distance,
        source_query = EXCLUDED.source_query,
        source_url = EXCLUDED.source_url,
        collected_at = EXCLUDED.collected_at,
        updated_at = CURRENT_TIMESTAMP
"""

MATCH_SQL = """
    UPDATE customer_candidates AS candidate
    SET crm_customer_id = (
            SELECT customer.id
            FROM customers AS customer
            WHERE regexp_replace(lower(customer.customer_name), '[^a-z0-9]+', '', 'g')
                  = regexp_replace(lower(candidate.customer_name), '[^a-z0-9]+', '', 'g')
            ORDER BY customer.id
            LIMIT 1
        ),
        updated_at = CURRENT_TIMESTAMP
    WHERE candidate.source = %s
"""


def blank_to_none(value: str | None):
    value = (value or "").strip()
    return value or None


def load_rows(csv_path: Path) -> list[dict]:
    with csv_path.open(newline="", encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))

    required = {"source", "source_external_id", "customer_name"}
    if not rows:
        raise ValueError(f"CSV has no data rows: {csv_path}")
    missing = required.difference(rows[0])
    if missing:
        raise ValueError(f"CSV is missing required columns: {', '.join(sorted(missing))}")

    cleaned = []
    for line_number, row in enumerate(rows, start=2):
        item = {key: blank_to_none(value) for key, value in row.items()}
        if not all(item.get(key) for key in required):
            raise ValueError(f"CSV line {line_number} has a blank required field")
        item["source"] = item["source"].upper()
        cleaned.append(item)
    return cleaned


def main():
    parser = argparse.ArgumentParser(description="Import APC CSV into customer_candidates")
    parser.add_argument("csv_path", nargs="?", type=Path, default=DEFAULT_CSV)
    args = parser.parse_args()
    csv_path = args.csv_path.resolve()
    rows = load_rows(csv_path)
    source = rows[0]["source"]

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(SCHEMA_FILE.read_text(encoding="utf-8"))

            keys = [(row["source"], row["source_external_id"]) for row in rows]
            cursor.execute(
                """
                SELECT source, source_external_id
                FROM customer_candidates
                WHERE source = %s AND source_external_id = ANY(%s)
                """,
                (source, [row["source_external_id"] for row in rows]),
            )
            existing = set(cursor.fetchall())

            cursor.executemany(UPSERT_SQL, rows)
            cursor.execute(MATCH_SQL, (source,))

            cursor.execute(
                """
                SELECT candidate.customer_name, customer.id, customer.customer_name
                FROM customer_candidates AS candidate
                JOIN customers AS customer ON customer.id = candidate.crm_customer_id
                WHERE candidate.source = %s
                ORDER BY candidate.customer_name
                """,
                (source,),
            )
            matches = cursor.fetchall()

    inserted = sum(key not in existing for key in keys)
    print(f"CSV rows: {len(rows)}")
    print(f"Inserted: {inserted}")
    print(f"Updated: {len(rows) - inserted}")
    print(f"Existing CRM matches: {len(matches)}")
    for candidate_name, customer_id, customer_name in matches:
        print(f"- {candidate_name} -> customers.id={customer_id} ({customer_name})")


if __name__ == "__main__":
    main()
