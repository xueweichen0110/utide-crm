import os
from datetime import datetime

import psycopg
import requests
from dotenv import load_dotenv

from wecom_mapping import CUSTOMER_SYNC_FIELD_MAP


load_dotenv()

DB_CONFIG = {
    "host": os.getenv("DB_HOST"),
    "port": os.getenv("DB_PORT", "5432"),
    "dbname": os.getenv("DB_NAME"),
    "user": os.getenv("DB_USER"),
    "password": os.getenv("DB_PASSWORD"),
}

WEBHOOK_URL = os.getenv("WECOM_WEBHOOK_URL")


def get_pending_customers(conn):
    with conn.cursor() as cur:
        cur.execute("""
            SELECT
                id,
                customer_code,
                customer_name,
                customer_type,
                country_region,
                source,
                customer_rating,
                wecom_record_id
            FROM customers
            WHERE sync_status = 'pending'
            ORDER BY id;
        """)

        columns = [desc.name for desc in cur.description]

        return [
            dict(zip(columns, row))
            for row in cur.fetchall()
        ]


def build_wecom_values(customer):
    values = {}

    for db_field, wecom_field_id in CUSTOMER_SYNC_FIELD_MAP.items():
        value = customer.get(db_field)

        if value is None:
            continue

        if isinstance(value, str) and not value.strip():
            continue

        values[wecom_field_id] = [
            {
                "type": "text",
                "text": str(value)
            }
        ]

    return values


def insert_wecom_record(customer):
    values = build_wecom_values(customer)

    payload = {
        "add_records": [
            {
                "values": values
            }
        ]
    }

    headers = {
        "Content-Type": "application/json"
    }

    response = requests.post(
        WEBHOOK_URL,
        json=payload,
        headers=headers,
        timeout=10
    )

    response.raise_for_status()

    result = response.json()

    print("企业微信返回：", result)

    if result.get("errcode") != 0:
        raise RuntimeError(
            f"WeCom webhook failed: "
            f"{result.get('errcode')} - {result.get('errmsg')}"
        )

    add_records = result.get("add_records", [])

    if not add_records:
        raise RuntimeError(
            "企业微信返回 errcode=0，但没有返回 add_records"
        )

    record_id = add_records[0].get("record_id")

    if not record_id:
        raise RuntimeError(
            "新增成功，但企业微信没有返回 record_id"
        )

    return record_id


def mark_synced(conn, customer_id, record_id):
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE customers
            SET
                wecom_record_id = %s,
                sync_status = 'synced',
                last_synced_at = CURRENT_TIMESTAMP,
                sync_error = NULL
            WHERE id = %s;
        """, (record_id, customer_id))


def mark_failed(conn, customer_id, error):
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE customers
            SET
                sync_status = 'failed',
                sync_error = %s
            WHERE id = %s;
        """, (str(error), customer_id))

def update_wecom_record(customer):
    values = build_wecom_values(customer)

    payload = {
        "update_records": [
            {
                "record_id": customer["wecom_record_id"],
                "values": values
            }
        ]
    }

    headers = {
        "Content-Type": "application/json"
    }

    response = requests.post(
        WEBHOOK_URL,
        json=payload,
        headers=headers,
        timeout=10
    )

    response.raise_for_status()

    result = response.json()

    print("企业微信更新返回：", result)

    if result.get("errcode") != 0:
        raise RuntimeError(
            f"WeCom update failed: "
            f"{result.get('errcode')} - {result.get('errmsg')}"
        )

    return True
def main():
    with psycopg.connect(**DB_CONFIG) as conn:

        customers = get_pending_customers(conn)

        print(f"Found {len(customers)} pending customers")

        for customer in customers:

            try:

                # Existing WeCom record → UPDATE
                if customer["wecom_record_id"]:

                    update_wecom_record(customer)

                    mark_synced(
                        conn,
                        customer["id"],
                        customer["wecom_record_id"]
                    )

                    conn.commit()

                    print(
                        f"Updated {customer['customer_code']} "
                        f"→ record_id={customer['wecom_record_id']}"
                    )

                # No WeCom record → INSERT
                else:

                    record_id = insert_wecom_record(customer)

                    mark_synced(
                        conn,
                        customer["id"],
                        record_id
                    )

                    conn.commit()

                    print(
                        f"Inserted {customer['customer_code']} "
                        f"→ record_id={record_id}"
                    )

            except Exception as e:

                conn.rollback()

                mark_failed(
                    conn,
                    customer["id"],
                    str(e)
                )

                conn.commit()

                print(
                    f"Failed {customer['customer_code']}: {e}"
                )


if __name__ == "__main__":
    main()
