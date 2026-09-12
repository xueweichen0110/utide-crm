import pandas as pd
import requests
from io import StringIO
import re
from app.db import get_connection
import hashlib

US_STATE_RE = re.compile(r"^[A-Z]{2}$")


def normalize_columns(df):
    cleaned = []

    for col in df.columns:
        col = str(col)

        # 把 non-breaking space 转成普通空格
        col = col.replace("\xa0", " ")

        # 合并连续空格
        col = re.sub(r"\s+", " ", col).strip()

        # 删除表头末尾 FDA 脚注数字，例如：
        # "Initial Registration Date 1"
        # "Last Inspection 2"
        # "Action Based on Last Inspection 4,5"
        col = re.sub(r"\s+\d+(?:,\d+)*$", "", col)

        cleaned.append(col)

    df.columns = cleaned
    return df

def parse_date(value):
    if pd.isna(value):
        return None

    return pd.to_datetime(
        value,
        errors="coerce"
    ).date()

def parse_facility(value):

    if pd.isna(value):
        return None, None, None

    value = " ".join(str(value).split())

    parts = [
        p.strip()
        for p in value.rsplit(",", 2)
    ]

    if len(parts) == 3:

        company, city, state = parts

        if US_STATE_RE.match(state):
            return company, city, state

    return value, None, None

FDA_URL = (
    "https://www.fda.gov/drugs/human-drug-compounding/"
    "registered-outsourcing-facilities"
)

def parse_contact(value):
    if pd.isna(value):
        return None, None

    value = " ".join(str(value).split())

    # 匹配美国电话号码，例如：
    # 1-754-265-4280
    # 754-265-4280
    # 800-995-4363
    phone_pattern = r"(\+?1[\s.-]?)?\d{3}[\s.-]\d{3}[\s.-]\d{4}$"

    match = re.search(phone_pattern, value)

    if match:
        contact_phone = match.group(0).strip()
        contact_name = value[:match.start()].strip()

        return contact_name, contact_phone

    return value, None

def clean_fda_503b(df):
    records = []

    for _, row in df.iterrows():

        facility_name, city, state = parse_facility(
            row.get("Facility")
        )

        contact_name, contact_phone = parse_contact(
            row.get("Contact")
        )

        record = {
            "facility_name": facility_name,
            "city": city,
            "state": state,

            "contact_name": contact_name,
            "contact_phone": contact_phone,

            "initial_registration_date":
                parse_date(row.get("Initial Registration Date")),

            "most_recent_registration_date":
                parse_date(row.get("Most Recent Registration Date")),

            "last_inspection":
                row.get("Last Inspection"),

            "form_483_issued":
                row.get("Form 483 Issued?"),

            "recall_conducted":
                row.get("Recall Conducted?"),

            "inspection_action":
                row.get("Action Based on Last Inspection"),

            "bulk_sterile":
                row.get(
                    "Intends to Compound Sterile Drugs From Bulk Substances"
                ),

            "source_url": FDA_URL,
                    "source_key": make_source_key(
                        facility_name,
                        city,
                        state
                    ),
        }

        records.append(record)

    return pd.DataFrame(records)

def fetch_fda_503b():

    headers = {
        "User-Agent": (
            "Mozilla/5.0 Utide Market Intelligence "
            "contact: your-email@example.com"
        )
    }

    response = requests.get(
        FDA_URL,
        headers=headers,
        timeout=30,
    )

    response.raise_for_status()

    tables = pd.read_html(StringIO(response.text))

    for table in tables:

        columns = [str(c) for c in table.columns]

        if (
            "Facility" in columns
            and "Contact" in columns
        ):
            table = normalize_columns(table)
            return table

    raise RuntimeError(
        "Could not find FDA 503B facility table"
    )

import hashlib


def make_source_key(facility_name, city, state):
    raw = "|".join([
        facility_name or "",
        city or "",
        state or "",
    ]).lower()

    raw = " ".join(raw.split())

    return hashlib.sha256(
        raw.encode("utf-8")
    ).hexdigest()

UPSERT_SQL = """
INSERT INTO fda_503b_facilities (
    facility_name,
    city,
    state,
    contact_name,
    contact_phone,
    initial_registration_date,
    most_recent_registration_date,
    last_inspection,
    form_483_issued,
    recall_conducted,
    inspection_action,
    bulk_sterile,
    source_url,
    source_key,
    is_active,
    last_seen_at
)
VALUES (
    %(facility_name)s,
    %(city)s,
    %(state)s,
    %(contact_name)s,
    %(contact_phone)s,
    %(initial_registration_date)s,
    %(most_recent_registration_date)s,
    %(last_inspection)s,
    %(form_483_issued)s,
    %(recall_conducted)s,
    %(inspection_action)s,
    %(bulk_sterile)s,
    %(source_url)s,
    %(source_key)s,
    TRUE,
    NOW()
)
ON CONFLICT (source_key)
DO UPDATE SET
    facility_name = EXCLUDED.facility_name,
    city = EXCLUDED.city,
    state = EXCLUDED.state,
    contact_name = EXCLUDED.contact_name,
    contact_phone = EXCLUDED.contact_phone,
    initial_registration_date = EXCLUDED.initial_registration_date,
    most_recent_registration_date = EXCLUDED.most_recent_registration_date,
    last_inspection = EXCLUDED.last_inspection,
    form_483_issued = EXCLUDED.form_483_issued,
    recall_conducted = EXCLUDED.recall_conducted,
    inspection_action = EXCLUDED.inspection_action,
    bulk_sterile = EXCLUDED.bulk_sterile,
    source_url = EXCLUDED.source_url,
    is_active = TRUE,
    last_seen_at = NOW(),
    updated_at = NOW();
"""
def save_to_postgres(conn, df):
    records = (
        df.astype(object)
        .where(pd.notna(df), None)
        .to_dict("records")
    )

    with conn.cursor() as cur:
        cur.execute("""
            UPDATE fda_503b_facilities
            SET is_active = FALSE
        """)

        for record in records:
            cur.execute(
                UPSERT_SQL,
                record
            )

    conn.commit()

if __name__ == "__main__":

    raw_df = fetch_fda_503b()

    clean_df = clean_fda_503b(raw_df)

    print(f"Total facilities: {len(clean_df)}")

    conn = get_connection()

    try:
        bad_states = clean_df[
    clean_df["state"].notna()
    & (clean_df["state"].astype(str).str.len() > 2)
]

        print("\nBAD STATES:")
        print(
            bad_states[
                ["facility_name", "city", "state"]
            ].to_string(index=False)
        )
        save_to_postgres(conn, clean_df)
        print(
            f"Successfully synced "
            f"{len(clean_df)} FDA 503B facilities"
        )
    finally:
        conn.close()