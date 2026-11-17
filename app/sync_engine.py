import os

from psycopg.rows import dict_row
from datetime import date, datetime
from app.mappings.intelligence_runs import (
    INTELLIGENCE_RUN_FIELD_MAP,
    INTELLIGENCE_RUN_FIELD_TYPES,
)
from app.mappings.lead_signals import (
    LEAD_SIGNAL_FIELD_MAP,
    LEAD_SIGNAL_FIELD_TYPES,
)


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default

    return value.strip().lower() in {
        "1",
        "true",
        "yes",
        "y",
        "on",
    }


from app.wecom_client import (
    find_smartsheet_records_by_text_field,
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

from app.mappings.lead_screening_results import (
    LEAD_SCREENING_FIELD_MAP,
    LEAD_SCREENING_FIELD_TYPES,
)

from app.mappings.fda_503b_facilities import (
    FDA_503B_FIELD_MAP,
    FDA_503B_FIELD_TYPES,
)

ALLOWED_SYNC_TABLES = {
    "customers",
    "contacts",
    "opportunities",
    "sales_activities",
    "lead_signals",
    "intelligence_runs",
    "lead_screening_results",
    "fda_503b_facilities",
}


# ============================================================
# Shared helpers
# ============================================================


def build_wecom_values(record, field_map, field_types):
    """Convert one PostgreSQL record into WeCom SmartSheet field values."""
    values = {}

    for db_field, wecom_field_id in field_map.items():
        if not wecom_field_id:
            raise RuntimeError(
                f"WeCom field ID is not configured for {db_field}."
            )

        value = record.get(db_field)

        if field_types.get(db_field) == "location":
            latitude = record.get("company_latitude")
            longitude = record.get("company_longitude")
            title = record.get("company_address") or record.get("company_name")
            value = (
                {
                    "latitude": latitude,
                    "longitude": longitude,
                    "source_type": 1,
                    "title": title,
                }
                if latitude is not None and longitude is not None
                else None
            )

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
        # elif field_type == "single_select":
        #     # 单选字段传单个对象，不是数组
        #     values[wecom_field_id] = {
        #         "text": str(value),
        #     }

        elif field_type == "multiple_select":
            if isinstance(value, (list, tuple, set)):
                items = list(value)

            elif isinstance(value, str):
                cleaned = value.strip()

                # Handle PostgreSQL array string:
                # {Tirzepatide,Semaglutide,Sermorelin}
                if cleaned.startswith("{") and cleaned.endswith("}"):
                    cleaned = cleaned[1:-1]

                items = [
                    item.strip().strip('"')
                    for item in cleaned.split(",")
                    if item.strip()
                ]

            else:
                items = [value]

            values[wecom_field_id] = [
                {"text": str(item).strip()}
                for item in items
                if item is not None and str(item).strip()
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

        elif field_type == "email":
            values[wecom_field_id] = str(value).strip()

        elif field_type == "two_way_link_records":
            record_ids = (
                list(value)
                if isinstance(value, (list, tuple, set))
                else [value]
            )
            values[wecom_field_id] = [
                {"record_id": str(record_id)}
                for record_id in record_ids
                if record_id is not None and str(record_id).strip()
            ]

        elif field_type == "user":
            values[wecom_field_id] = [
                {
                    "user_id": str(value)
                }
            ]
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

        elif field_type == "location":
            values[wecom_field_id] = [
                {
                    "latitude": str(value["latitude"]),
                    "longitude": str(value["longitude"]),
                    "source_type": value.get("source_type", 1),
                    "title": str(value.get("title") or ""),
                }
            ]

        # elif field_type == "date_time":
        #     if isinstance(value, datetime):
        #         values[wecom_field_id] = [
        #             {
        #                 "type": "text",
        #                 "text": value.strftime("%Y-%m-%d %H:%M:%S")
        #             }
        #         ]
        #     else:
        #         raise ValueError(
        #             f"Invalid date_time value for '{db_field}': {value}"
        #         )
        elif field_type == "text_date":
            if isinstance(value, datetime):
                from zoneinfo import ZoneInfo
                if value.tzinfo is None:
                    raise ValueError(f"Missing timezone for '{db_field}'")
                value = value.astimezone(ZoneInfo("Asia/Shanghai")).date()
            if not isinstance(value, date):
                raise ValueError(f"Invalid text date for '{db_field}'")
            values[wecom_field_id] = [{"type": "text", "text": value.isoformat()}]

        elif field_type == "date_time":
            if isinstance(value, date) and not isinstance(value, datetime):
                value = datetime.combine(
                    value,
                    datetime.min.time(),
                )

            if isinstance(value, datetime):
                values[wecom_field_id] = str(
                    int(value.timestamp() * 1000)
                )
            else:
                raise ValueError(
                    f"Invalid date_time value for "
                    f"'{db_field}': {value}"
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
        
        elif field_type == "currency":
            values[wecom_field_id] = float(value)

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

        if str(record.get('sync_error') or '').startswith('ADD_RESULT_UNCONFIRMED:') and not record.get('wecom_record_id'):
            print(f"Skipped {table_name} {display_code}: remote creation requires reconciliation")
            continue
        add_started = False
        try:
            if not isinstance(webhook_url,str) or not webhook_url.startswith(('https://','http://')):
                raise ValueError('CRM webhook is not configured')
            if validate_record:
                validate_record(record)

            values = build_wecom_values(
                record,
                field_map,
                field_types,
            )

            existing_record_id = record.get("wecom_record_id")

            if existing_record_id:
                send_update_record(
                    webhook_url,
                    existing_record_id,
                    values,
                )
                record_id = existing_record_id
                action = "Updated"
            else:
                # Commit the uncertainty marker BEFORE HTTP. A crash after this point
                # must not turn into a second remote creation on the next scheduler run.
                mark_failed(conn, table_name, row_id, 'ADD_RESULT_UNCONFIRMED: creation attempt pending reconciliation')
                conn.commit()
                add_started = True
                record_id = send_add_record(
                    webhook_url,
                    values,
                )
                action = "Inserted"

            mark_synced(
                conn,
                table_name,
                row_id,
                record_id,
            )
            conn.commit()

            print(f"{action} {table_name[:-1]} {display_code} → {record_id}")

        except Exception as exc:
            conn.rollback()

            mark_failed(
                conn,
                table_name,
                row_id,
                "ADD_RESULT_UNCONFIRMED: remote creation outcome requires reconciliation" if add_started else exc,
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
                ct.customer_id AS contact_customer_id,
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
    _validate_related_customers(opportunity)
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
                ct.customer_id AS contact_customer_id,
                o.customer_id AS opportunity_customer_id,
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
            ORDER BY sa.id
            """
        )
        return cur.fetchall()

def get_sales_activity_by_code(
    conn,
    db_activity_code,
):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT
                sa.*,
                ct.customer_id AS contact_customer_id,
                o.customer_id AS opportunity_customer_id,

                c.wecom_record_id
                    AS customer_wecom_record_id,

                ct.wecom_record_id
                    AS contact_wecom_record_id,

                o.wecom_record_id
                    AS opportunity_wecom_record_id

            FROM sales_activities sa

            JOIN customers c
                ON sa.customer_id = c.id

            LEFT JOIN contacts ct
                ON sa.contact_id = ct.id

            LEFT JOIN opportunities o
                ON sa.opportunity_id = o.id

            WHERE sa.db_activity_code = %s
            """,
            (db_activity_code,),
        )

        return cur.fetchall()

def _validate_sales_activity(activity):
    _validate_related_customers(activity)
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


def _validate_related_customers(record):
    customer_id=record.get('customer_id')
    for kind,label in (('contact','联系人'),('opportunity','商机')):
        if record.get(kind+'_id') is not None and (
            customer_id is None or record.get(kind+'_customer_id')!=customer_id
        ):
            raise RuntimeError(f'关联{label}与本记录不属于同一客户，已停止同步；请管理员核对PG关联')

def sync_sales_activity_by_code(
    conn,
    webhook_url,
    db_activity_code,
):
    records = get_sales_activity_by_code(
        conn,
        db_activity_code,
    )

    if not records:
        print(
            f"No sales activity found: "
            f"{db_activity_code}"
        )
        return

    print(
        f"Found {len(records)} sales activity "
        f"for code {db_activity_code}"
    )

    _sync_records(
        conn,
        webhook_url,
        records,
        table_name="sales_activities",
        code_field="db_activity_code",
        field_map=SALES_ACTIVITY_FIELD_MAP,
        field_types=SALES_ACTIVITY_FIELD_TYPES,
        validate_record=_validate_sales_activity,
    )

# ============================================================
# Lead Signals
# ============================================================
def get_pending_lead_signals(conn):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT *
            FROM lead_signals
            WHERE
                (
                    wecom_record_id IS NULL
                    OR sync_status IN ('pending', 'failed')
                    OR last_synced_at IS NULL
                    OR (
                        updated_at IS NOT NULL
                        AND updated_at > last_synced_at
                    )
                )
            ORDER BY id
            """
        )

        return cur.fetchall()


def sync_lead_signals(conn, webhook_url):
    signals = get_pending_lead_signals(conn)
    print(f"Found {len(signals)} pending lead_signals")
    lookup_config = {
        "corp_id": os.getenv("WECOM_CORP_ID"),
        "corp_secret": os.getenv("WECOM_SMARTSHEET_CORP_SECRET"),
        "doc_id": os.getenv("WECOM_LEAD_SIGNALS_DOC_ID"),
        "sheet_id": os.getenv("WECOM_LEAD_SIGNALS_SHEET_ID"),
        "field_id": LEAD_SIGNAL_FIELD_MAP.get("market_intelligence_code"),
    }
    lookup_enabled = _env_bool(
        "WECOM_LEAD_SIGNALS_LOOKUP_ENABLED",
        default=True,
    )

    missing = [name for name, value in lookup_config.items() if not value]
    if (
        lookup_enabled
        and missing
        and any(not signal.get("wecom_record_id") for signal in signals)
    ):
        raise RuntimeError(
            "Lead signal idempotency lookup is not configured; missing: "
            + ", ".join(missing)
        )

    for signal in signals:
        row_id = signal["id"]
        code = signal.get("market_intelligence_code")
        try:
            if not code:
                raise RuntimeError("market_intelligence_code is required")
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (code,))
                cur.execute(
                    "SELECT wecom_record_id FROM lead_signals WHERE id = %s FOR UPDATE",
                    (row_id,),
                )
                current = cur.fetchone()
            existing_record_id = current[0] if current else None
            values = build_wecom_values(
                signal, LEAD_SIGNAL_FIELD_MAP, LEAD_SIGNAL_FIELD_TYPES
            )
            if existing_record_id:
                send_update_record(webhook_url, existing_record_id, values)
                record_id = existing_record_id
                action = "Updated"
            else:
                if lookup_enabled:
                    matches = find_smartsheet_records_by_text_field(
                        expected_value=code, **lookup_config
                    )
                    if len(matches) > 1:
                        raise RuntimeError(
                            f"Duplicate WeCom market intelligence code {code}: "
                            f"found {len(matches)} records ({', '.join(matches)}); "
                            "creation skipped"
                        )
                    if matches:
                        record_id = matches[0]
                        action = "Reused"
                    else:
                        record_id = send_add_record(webhook_url, values)
                        action = "Inserted"
                else:
                    # Temporary mode before WeCom API trusted-IP registration.
                    # Intentionally skip lookup API and create directly via webhook.
                    # Do NOT use API failure as a fallback condition.
                    record_id = send_add_record(webhook_url, values)
                    action = "Inserted (lookup disabled)"
            mark_synced(conn, "lead_signals", row_id, record_id)
            conn.commit()
            print(f"{action} lead_signal {code} → {record_id}")
        except Exception as exc:
            conn.rollback()
            mark_failed(conn, "lead_signals", row_id, exc)
            conn.commit()
            print(f"Failed lead_signal {code or row_id}: {exc}")

# ============================================================
# Intelligence Runs
# ============================================================
def get_pending_intelligence_runs(conn):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT *
            FROM intelligence_runs
            WHERE
                wecom_record_id IS NULL
                OR sync_status IN ('pending', 'failed')
                OR last_synced_at IS NULL
            ORDER BY id
            """
        )

        return cur.fetchall()


def sync_intelligence_runs(
    conn,
    webhook_url,
):
    runs = get_pending_intelligence_runs(
        conn
    )

    _sync_records(
        conn,
        webhook_url,
        runs,
        table_name="intelligence_runs",
        code_field="id",
        field_map=INTELLIGENCE_RUN_FIELD_MAP,
        field_types=INTELLIGENCE_RUN_FIELD_TYPES,
    )

# ============================================================
# Lead Screening Results
# ============================================================

def get_pending_lead_screening_results(conn):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT *
            FROM lead_screening_results
            WHERE
                (
                    wecom_record_id IS NULL
                    OR sync_status IN ('pending', 'failed')
                    OR last_synced_at IS NULL
                    OR (
                        updated_at IS NOT NULL
                        AND updated_at > last_synced_at
                    )
                )
            ORDER BY id
            """
        )

        return cur.fetchall()


def sync_lead_screening_results(conn, webhook_url, record_ids=None):
    records = get_pending_lead_screening_results(conn)
    if record_ids is not None:
        selected_ids = set(record_ids)
        records = [record for record in records if record["id"] in selected_ids]

    for record in records:
        lead_signal_id = record.get("lead_signal_id")

        if lead_signal_id:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT market_intelligence_code
                    FROM lead_signals
                    WHERE id = %s
                    """,
                    (lead_signal_id,),
                )

                row = cur.fetchone()

                if row:
                    record["market_intelligence_code"] = row[0]

        company_name = record.get("company_name")
        if company_name:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT DISTINCT wecom_record_id
                    FROM lead_signals
                    WHERE wecom_record_id IS NOT NULL
                      AND REGEXP_REPLACE(
                            LOWER(BTRIM(company_name)),
                            '[^a-z0-9]+', '', 'g'
                          ) = REGEXP_REPLACE(
                            LOWER(BTRIM(%s)),
                            '[^a-z0-9]+', '', 'g'
                          )
                    ORDER BY wecom_record_id
                    """,
                    (company_name,),
                )
                record["market_intelligence_record_ids"] = [
                    row[0] for row in cur.fetchall()
                ]

    _sync_records(
        conn,
        webhook_url,
        records,
        table_name="lead_screening_results",
        code_field="screening_id",
        field_map=LEAD_SCREENING_FIELD_MAP,
        field_types=LEAD_SCREENING_FIELD_TYPES,
    )


def sync_candidate_screening_results(conn, webhook_url):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT *
            FROM lead_screening_results
            WHERE customer_candidate_id IS NOT NULL
              AND (
                    wecom_record_id IS NULL
                    OR sync_status IN ('pending', 'failed')
                    OR last_synced_at IS NULL
                    OR (
                        updated_at IS NOT NULL
                        AND updated_at > last_synced_at
                    )
              )
            ORDER BY id
            """
        )
        records = cur.fetchall()

    _sync_records(
        conn,
        webhook_url,
        records,
        table_name="lead_screening_results",
        code_field="screening_id",
        field_map=LEAD_SCREENING_FIELD_MAP,
        field_types=LEAD_SCREENING_FIELD_TYPES,
    )

# ============================================================
# FDA 503B Facilities
# ============================================================

def get_pending_fda_503b_facilities(conn):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT *
            FROM fda_503b_facilities
            WHERE
                wecom_record_id IS NULL
                OR sync_status IN ('pending', 'failed')
                OR last_synced_at IS NULL
                OR (
                    updated_at IS NOT NULL
                    AND last_synced_at IS NOT NULL
                    AND updated_at > last_synced_at
                )
            ORDER BY id
            """
        )
        return cur.fetchall()


def sync_fda_503b_facilities(conn, webhook_url):
    facilities = get_pending_fda_503b_facilities(conn)

    _sync_records(
        conn,
        webhook_url,
        facilities,
        table_name="fda_503b_facilities",
        code_field="facility_name",
        field_map=FDA_503B_FIELD_MAP,
        field_types=FDA_503B_FIELD_TYPES,
    )

def sync_fda_503b_leads(conn, *, config, limit=1, facility_id=None, apply=False):
    """Preview or link FDA sources without running AI scoring or outreach."""
    from app.fda_lead_linking import run
    return run(conn, config=config, limit=limit, facility_id=facility_id, apply=apply)
