from app.mappings.contacts import (
    CONTACT_FIELD_MAP,
    CONTACT_FIELD_TYPES,
)

def get_pending_contacts(conn):
    with conn.cursor() as cur:
        cur.execute("""
            SELECT
                c.id,
                c.contact_code,
                c.contact_name,
                c.position,
                c.department,
                c.email,
                c.phone,
                c.wecom_record_id,

                c.customer_id,

                -- 关键：
                -- 把 PostgreSQL customer_id 转成企业微信 record_id
                cu.wecom_record_id AS customer_wecom_record_id

            FROM contacts c

            JOIN customers cu
                ON c.customer_id = cu.id

            WHERE c.sync_status = 'pending'

            ORDER BY c.id
        """)

        columns = [desc.name for desc in cur.description]

        return [
            dict(zip(columns, row))
            for row in cur.fetchall()
        ]

def mark_contact_synced(conn, contact_id, record_id):
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE contacts
            SET
                wecom_record_id = %s,
                sync_status = 'synced',
                last_synced_at = CURRENT_TIMESTAMP,
                sync_error = NULL
            WHERE id = %s
        """, (record_id, contact_id))


def mark_contact_failed(conn, contact_id, error):
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE contacts
            SET
                sync_status = 'failed',
                sync_error = %s
            WHERE id = %s
        """, (str(error), contact_id))

def sync_contacts(conn, webhook_url):
    contacts = get_pending_contacts(conn)

    print(f"Found {len(contacts)} pending contacts")

    for contact in contacts:

        try:
            # 如果Customer还没同步到企业微信，
            # 就不能建立关联字段
            if not contact["customer_wecom_record_id"]:
                raise RuntimeError(
                    f"Customer {contact['customer_id']} "
                    "has not been synced to WeCom yet."
                )

            values = build_wecom_values(
                contact,
                CONTACT_FIELD_MAP,
                CONTACT_FIELD_TYPES
            )

            if contact["wecom_record_id"]:
                send_update_record(
                    webhook_url,
                    contact["wecom_record_id"],
                    values
                )

                record_id = contact["wecom_record_id"]

                print(
                    f"Updated contact "
                    f"{contact['contact_code']} "
                    f"→ {record_id}"
                )

            else:
                record_id = send_add_record(
                    webhook_url,
                    values
                )

                print(
                    f"Inserted contact "
                    f"{contact['contact_code']} "
                    f"→ {record_id}"
                )

            mark_contact_synced(
                conn,
                contact["id"],
                record_id
            )

            conn.commit()

        except Exception as e:
            conn.rollback()

            mark_contact_failed(
                conn,
                contact["id"],
                e
            )

            conn.commit()

            print(
                f"Failed contact "
                f"{contact['contact_code']}: {e}"
            )

def build_wecom_values(record, field_map, field_types):
    values = {}

    for db_field, wecom_field_id in field_map.items():
        value = record.get(db_field)

        if value is None:
            continue

        if isinstance(value, str) and not value.strip():
            continue

        field_type = field_types.get(db_field, "text")

        if field_type == "text":
            values[wecom_field_id] = [
                {
                    "type": "text",
                    "text": str(value)
                }
            ]

        elif field_type == "single_select":
            values[wecom_field_id] = [
                {
                    "text": str(value)
                }
            ]

        elif field_type == "number":
            values[wecom_field_id] = value

        elif field_type == "url":

            values[wecom_field_id] = [

                {

                    "type": "url",

                    "text": str(value),

                    "link": (

                        str(value)

                        if str(value).startswith(("http://", "https://", "mailto:"))

                        else f"mailto:{value}"

                    )

                }

            ]


        elif field_type == "phone":

            phone_val = "".join(

                filter(str.isdigit, str(value))

            )

            if phone_val:
                values[wecom_field_id] = phone_val

        elif field_type == "two_way_link_records":
            values[wecom_field_id] = [
                {
                    "record_id": str(value)
                }
            ]

        else:
            raise ValueError(
                f"Unsupported field type: {field_type}"
            )

    return values

from app.wecom_client import (
    send_add_record,
    send_update_record,
)

from app.mappings.customers import (
    CUSTOMER_FIELD_MAP,
    CUSTOMER_FIELD_TYPES,
)


def get_pending_customers(conn):
    with conn.cursor() as cur:
        cur.execute("""
            SELECT
                id,
                customer_code,
                customer_name,
                source,
                wecom_record_id
            FROM customers
            WHERE sync_status = 'pending'
            ORDER BY id
        """)

        columns = [desc.name for desc in cur.description]

        return [
            dict(zip(columns, row))
            for row in cur.fetchall()
        ]


def mark_synced(conn, customer_id, record_id):
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE customers
            SET
                wecom_record_id = %s,
                sync_status = 'synced',
                last_synced_at = CURRENT_TIMESTAMP,
                sync_error = NULL
            WHERE id = %s
        """, (record_id, customer_id))


def mark_failed(conn, customer_id, error):
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE customers
            SET
                sync_status = 'failed',
                sync_error = %s
            WHERE id = %s
        """, (str(error), customer_id))

def sync_customers(conn, webhook_url):
    customers = get_pending_customers(conn)

    print(f"Found {len(customers)} pending customers")

    for customer in customers:
        try:
            values = build_wecom_values(
                customer,
                CUSTOMER_FIELD_MAP,
                CUSTOMER_FIELD_TYPES
            )

            if customer["wecom_record_id"]:
                send_update_record(
                    webhook_url,
                    customer["wecom_record_id"],
                    values
                )

                record_id = customer["wecom_record_id"]

                print(
                    f"Updated {customer['customer_code']} "
                    f"→ {record_id}"
                )

            else:
                record_id = send_add_record(
                    webhook_url,
                    values
                )

                print(
                    f"Inserted {customer['customer_code']} "
                    f"→ {record_id}"
                )

            mark_synced(
                conn,
                customer["id"],
                record_id
            )

            conn.commit()

        except Exception as e:
            conn.rollback()

            mark_failed(
                conn,
                customer["id"],
                e
            )

            conn.commit()

            print(
                f"Failed {customer['customer_code']}: {e}"
            )