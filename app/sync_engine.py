from psycopg.rows import dict_row
from datetime import date, datetime

from app.wecom_client import (
    send_add_record,
    send_update_record,
)

from app.mappings.customers import (
    CUSTOMER_FIELD_MAP,
    CUSTOMER_FIELD_TYPES,
)

from app.mappings.contacts import (
    CONTACT_FIELD_MAP,
    CONTACT_FIELD_TYPES,
)

from app.mappings.opportunities import (
    OPPORTUNITY_FIELD_MAP,
    OPPORTUNITY_FIELD_TYPES,
)

from app.mappings.sales_activities import (
    SALES_ACTIVITY_FIELD_MAP,
    SALES_ACTIVITY_FIELD_TYPES,
)


ALLOWED_SYNC_TABLES = {
    "customers",
    "contacts",
    "opportunities",
    "sales_activities",
}


# ============================================================
# Shared helpers
# ============================================================


def build_wecom_values(record, field_map, field_types):
    """Convert one PostgreSQL record into WeCom SmartSheet field values."""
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
                    "text": str(value),
                }
            ]

        elif field_type == "single_select":
            values[wecom_field_id] = [
                {
                    "text": str(value),
                }
            ]

        elif field_type == "number":
            values[wecom_field_id] = float(value)

        elif field_type == "url":
            text_value = str(value)
            values[wecom_field_id] = [
                {
                    "type": "url",
                    "text": text_value,
                    "link": (
                        text_value
                        if text_value.startswith(("http://", "https://", "mailto:"))
                        else f"mailto:{text_value}"
                    ),
                }
            ]

        elif field_type == "phone":
            phone_value = "".join(filter(str.isdigit, str(value)))
            if phone_value:
                values[wecom_field_id] = phone_value

        elif field_type == "two_way_link_records":
            values[wecom_field_id] = [
                {
                    "record_id": str(value),
                }
            ]

        elif field_type == "user":
            # Keep this format only if it matches the user-field payload
            # already validated in your WeCom SmartSheet setup.
            values[wecom_field_id] = [str(value)]

        elif field_type == "checkbox":
            if isinstance(value, bool):
                values[wecom_field_id] = value
            elif isinstance(value, (int, float)):
                values[wecom_field_id] = bool(value)
            elif isinstance(value, str):
                values[wecom_field_id] = (
                    value.strip().lower()
                    in ("true", "1", "yes", "y")
                )
            else:
                values[wecom_field_id] = bool(value)

        elif field_type == "date_time":
            if isinstance(value, datetime):
                values[wecom_field_id] = [
                    {
                        "type": "text",
                        "text": value.strftime("%Y-%m-%d %H:%M:%S")
                    }
                ]
            else:
                raise ValueError(
                    f"Invalid date_time value for '{db_field}': {value}"
                )

        elif field_type == "date":
            if isinstance(value, datetime):
                value = value.date()

            if isinstance(value, date):
                values[wecom_field_id] = str(
                    int(
                        datetime.combine(
                            value,
                            datetime.min.time()
                        ).timestamp() * 1000
                    )
                )
            else:
                raise ValueError(
                    f"Invalid date value for '{db_field}': {value}"
                )

        else:
            raise ValueError(
                f"Unsupported field type '{field_type}' for database field '{db_field}'"
            )

    return values


def mark_synced(conn, table_name, row_id, record_id):
    """Mark one PostgreSQL row as successfully synchronized."""
    if table_name not in ALLOWED_SYNC_TABLES:
        raise ValueError(f"Invalid sync table: {table_name}")

    with conn.cursor() as cur:
        cur.execute(
            f"""
            UPDATE {table_name}
            SET
                wecom_record_id = %s,
                sync_status = 'synced',
                last_synced_at = CURRENT_TIMESTAMP,
                sync_error = NULL
            WHERE id = %s
            """,
            (record_id, row_id),
        )


def mark_failed(conn, table_name, row_id, error):
    """Mark one PostgreSQL row as failed and preserve the error message."""
    if table_name not in ALLOWED_SYNC_TABLES:
        raise ValueError(f"Invalid sync table: {table_name}")

    with conn.cursor() as cur:
        cur.execute(
            f"""
            UPDATE {table_name}
            SET
                sync_status = 'failed',
                sync_error = %s
            WHERE id = %s
            """,
            (str(error)[:2000], row_id),
        )


# ============================================================
# Self-Healing helpers
# ============================================================

def is_record_not_found_error(exc: Exception) -> bool:
    """
    Determine if the exception indicates that the WeCom record
    does not exist (was deleted manually).
    """
    msg = str(exc).lower()
    # Common error codes / messages for "record not found"
    return (
        "40003" in msg or           # WeCom errcode for non-existent record
        "record not found" in msg or
        "记录不存在" in msg
    )


def invalidate_dependent_records(conn, table_name: str, row_id: int):
    """
    Mark all records that depend on this row as 'pending', so they
    will be re-synced with the new wecom_record_id.
    """
    with conn.cursor() as cur:
        if table_name == "customers":
            # Customers are referenced by contacts, opportunities, sales_activities
            cur.execute(
                """
                UPDATE contacts
                SET sync_status = 'pending', updated_at = CURRENT_TIMESTAMP
                WHERE customer_id = %s
                """,
                (row_id,)
            )
            cur.execute(
                """
                UPDATE opportunities
                SET sync_status = 'pending', updated_at = CURRENT_TIMESTAMP
                WHERE customer_id = %s
                """,
                (row_id,)
            )
            cur.execute(
                """
                UPDATE sales_activities
                SET sync_status = 'pending', updated_at = CURRENT_TIMESTAMP
                WHERE customer_id = %s
                """,
                (row_id,)
            )

        elif table_name == "contacts":
            # Contacts are referenced by opportunities and sales_activities
            cur.execute(
                """
                UPDATE opportunities
                SET sync_status = 'pending', updated_at = CURRENT_TIMESTAMP
                WHERE contact_id = %s
                """,
                (row_id,)
            )
            cur.execute(
                """
                UPDATE sales_activities
                SET sync_status = 'pending', updated_at = CURRENT_TIMESTAMP
                WHERE contact_id = %s
                """,
                (row_id,)
            )

        elif table_name == "opportunities":
            # Opportunities are referenced by sales_activities
            cur.execute(
                """
                UPDATE sales_activities
                SET sync_status = 'pending', updated_at = CURRENT_TIMESTAMP
                WHERE opportunity_id = %s
                """,
                (row_id,)
            )

        # sales_activities has no downstream dependencies, so do nothing


# ============================================================
# Core sync loop
# ============================================================

def _sync_records(
    conn,
    webhook_url,
    records,
    *,
    table_name,
    code_field,
    field_map,
    field_types,
    validate_record=None,
):
    """Shared add/update loop used by all four CRM tables."""
    print(f"Found {len(records)} pending {table_name}")

    for record in records:
        row_id = record["id"]
        display_code = record.get(code_field) or f"id={row_id}"

        try:
            if validate_record:
                validate_record(record)

            values = build_wecom_values(
                record,
                field_map,
                field_types,
            )

            existing_record_id = record.get("wecom_record_id")

            if existing_record_id:
                # -------------------------------------------------------
                # UPDATE: try to update; if record not found, self-heal
                # -------------------------------------------------------
                try:
                    send_update_record(
                        webhook_url,
                        existing_record_id,
                        values,
                    )
                    record_id = existing_record_id
                    action = "Updated"
                except Exception as update_exc:
                    # Check if it's a "record not found" error
                    if is_record_not_found_error(update_exc):
                        # Self-healing: recreate the record
                        print(
                            f"WeCom record {existing_record_id} for "
                            f"{table_name[:-1]} {display_code} not found, "
                            "recreating..."
                        )
                        try:
                            new_record_id = send_add_record(
                                webhook_url,
                                values,
                            )
                            # Update current record with new wecom_record_id
                            mark_synced(
                                conn,
                                table_name,
                                row_id,
                                new_record_id,
                            )
                            # Invalidate dependent records
                            invalidate_dependent_records(
                                conn,
                                table_name,
                                row_id,
                            )
                            conn.commit()
                            print(
                                f"Self-healed {table_name[:-1]} {display_code} "
                                f"→ {new_record_id}"
                            )
                            continue  # successfully handled, skip final mark_failed
                        except Exception as rebuild_exc:
                            # Rebuild failed, rollback and mark failed
                            conn.rollback()
                            mark_failed(
                                conn,
                                table_name,
                                row_id,
                                rebuild_exc,
                            )
                            conn.commit()
                            print(
                                f"Failed self-healing {table_name[:-1]} "
                                f"{display_code}: {rebuild_exc}"
                            )
                            continue  # skip further processing for this record
                    else:
                        # Other update errors: re-raise to be caught by outer except
                        raise
            else:
                # Insert new record
                record_id = send_add_record(
                    webhook_url,
                    values,
                )
                action = "Inserted"

            # If we reached here (update success or insert success), mark synced
            mark_synced(
                conn,
                table_name,
                row_id,
                record_id,
            )
            conn.commit()
            print(f"{action} {table_name[:-1]} {display_code} → {record_id}")

        except Exception as exc:
            # Catch-all for any other failure (including validation errors,
            # network issues, etc.)
            conn.rollback()
            mark_failed(
                conn,
                table_name,
                row_id,
                exc,
            )
            conn.commit()
            print(f"Failed {table_name[:-1]} {display_code}: {exc}")


# ============================================================
# Customers
# ============================================================


def get_pending_customers(conn):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT c.*
            FROM customers c
            WHERE
                c.wecom_record_id IS NULL
                OR c.sync_status IN ('pending', 'failed')
                OR c.last_synced_at IS NULL
                OR (
                    c.updated_at IS NOT NULL
                    AND c.last_synced_at IS NOT NULL
                    AND c.updated_at > c.last_synced_at
                )
            ORDER BY c.id
            """
        )
        return cur.fetchall()


def sync_customers(conn, webhook_url):
    customers = get_pending_customers(conn)

    _sync_records(
        conn,
        webhook_url,
        customers,
        table_name="customers",
        code_field="customer_code",
        field_map=CUSTOMER_FIELD_MAP,
        field_types=CUSTOMER_FIELD_TYPES,
    )


# ============================================================
# Contacts
# ============================================================


def get_pending_contacts(conn):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT
                c.*,
                cu.wecom_record_id AS customer_wecom_record_id
            FROM contacts c
            JOIN customers cu
                ON c.customer_id = cu.id
            WHERE
                c.wecom_record_id IS NULL
                OR c.sync_status IN ('pending', 'failed')
                OR c.last_synced_at IS NULL
                OR (
                    c.updated_at IS NOT NULL
                    AND c.last_synced_at IS NOT NULL
                    AND c.updated_at > c.last_synced_at
                )
            ORDER BY c.id
            """
        )
        return cur.fetchall()


def _validate_contact(contact):
    if not contact.get("customer_wecom_record_id"):
        raise RuntimeError(
            f"Customer {contact['customer_id']} has not been synced to WeCom yet."
        )


def sync_contacts(conn, webhook_url):
    contacts = get_pending_contacts(conn)

    _sync_records(
        conn,
        webhook_url,
        contacts,
        table_name="contacts",
        code_field="contact_code",
        field_map=CONTACT_FIELD_MAP,
        field_types=CONTACT_FIELD_TYPES,
        validate_record=_validate_contact,
    )


# ============================================================
# Opportunities
# ============================================================


def get_pending_opportunities(conn):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT
                o.*,
                c.wecom_record_id AS customer_wecom_record_id,
                ct.wecom_record_id AS contact_wecom_record_id
            FROM opportunities o
            JOIN customers c
                ON o.customer_id = c.id
            LEFT JOIN contacts ct
                ON o.contact_id = ct.id
            WHERE
                o.wecom_record_id IS NULL
                OR o.sync_status IN ('pending', 'failed')
                OR o.last_synced_at IS NULL
                OR (
                    o.updated_at IS NOT NULL
                    AND o.last_synced_at IS NOT NULL
                    AND o.updated_at > o.last_synced_at
                )
            ORDER BY o.id
            """
        )
        return cur.fetchall()


def _validate_opportunity(opportunity):
    if not opportunity.get("customer_wecom_record_id"):
        raise RuntimeError(
            f"Customer {opportunity['customer_id']} has not been synced to WeCom yet."
        )

    if (
        opportunity.get("contact_id") is not None
        and not opportunity.get("contact_wecom_record_id")
    ):
        raise RuntimeError(
            f"Contact {opportunity['contact_id']} has not been synced to WeCom yet."
        )


def sync_opportunities(conn, webhook_url):
    opportunities = get_pending_opportunities(conn)

    _sync_records(
        conn,
        webhook_url,
        opportunities,
        table_name="opportunities",
        code_field="db_opportunity_code",
        field_map=OPPORTUNITY_FIELD_MAP,
        field_types=OPPORTUNITY_FIELD_TYPES,
        validate_record=_validate_opportunity,
    )


# ============================================================
# Sales activities
# ============================================================


def get_pending_sales_activities(conn):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT
                sa.*,
                c.wecom_record_id AS customer_wecom_record_id,
                ct.wecom_record_id AS contact_wecom_record_id,
                o.wecom_record_id AS opportunity_wecom_record_id
            FROM sales_activities sa
            JOIN customers c
                ON sa.customer_id = c.id
            LEFT JOIN contacts ct
                ON sa.contact_id = ct.id
            LEFT JOIN opportunities o
                ON sa.opportunity_id = o.id
            WHERE
                sa.wecom_record_id IS NULL
                OR sa.sync_status IN ('pending', 'failed')
                OR sa.last_synced_at IS NULL
                OR (
                    sa.updated_at IS NOT NULL
                    AND sa.last_synced_at IS NOT NULL
                    AND sa.updated_at > sa.last_synced_at
                )
                AND sa.id = 1
            ORDER BY sa.id
            """
        )
        return cur.fetchall()


def _validate_sales_activity(activity):
    if not activity.get("customer_wecom_record_id"):
        raise RuntimeError(
            f"Customer {activity['customer_id']} has not been synced to WeCom yet."
        )

    if (
        activity.get("contact_id") is not None
        and not activity.get("contact_wecom_record_id")
    ):
        raise RuntimeError(
            f"Contact {activity['contact_id']} has not been synced to WeCom yet."
        )

    if (
        activity.get("opportunity_id") is not None
        and not activity.get("opportunity_wecom_record_id")
    ):
        raise RuntimeError(
            f"Opportunity {activity['opportunity_id']} has not been synced to WeCom yet."
        )


def sync_sales_activities(conn, webhook_url):
    activities = get_pending_sales_activities(conn)

    _sync_records(
        conn,
        webhook_url,
        activities,
        table_name="sales_activities",
        code_field="db_activity_code",
        field_map=SALES_ACTIVITY_FIELD_MAP,
        field_types=SALES_ACTIVITY_FIELD_TYPES,
        validate_record=_validate_sales_activity,
    )