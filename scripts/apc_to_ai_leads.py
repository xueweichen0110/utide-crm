from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
import os
import re
from collections import defaultdict

from dotenv import load_dotenv
from psycopg.rows import dict_row

from app.db import get_connection
from app.sync_engine import build_wecom_values
from app.wecom_client import (
    send_add_record,
    send_update_record,
)


# ============================================================
# WeCom config
# ============================================================

load_dotenv(".env")

AI_LEAD_WEBHOOK = os.getenv(
    "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL"
)

APC_WEBHOOK = os.getenv(
    "WECOM_APC_CUSTOMERS_WEBHOOK_URL"
)


# AI客户线索筛选
AI_FIELD_MAP = {
    "company_name": "fPMGcR",
    "source": "fa6nzk",
    "contact_phone": "fFsimI",
    "company_website": "fUDmDn",
    "company_address": "faRmYD",
    "ai_screening_status": "fn4sjM",
}

AI_FIELD_TYPES = {
    "company_name": "text",
    "source": "text",
    "contact_phone": "phone",
    "company_website": "url",
    "company_address": "text",
    "ai_screening_status": "single_select",
}


# APC客户源
APC_FIELD_MAP = {
    "entered_ai_screening": "fCLucw",
    "ai_lead_record_ids": "fT2xSQ",
}

APC_FIELD_TYPES = {
    "entered_ai_screening": "checkbox",
    "ai_lead_record_ids": "two_way_link_records",
}


# ============================================================
# Normalization
# ============================================================

LEGAL_SUFFIXES = {
    "inc",
    "incorporated",
    "llc",
    "ltd",
    "limited",
    "corp",
    "corporation",
    "company",
    "co",
    "pllc",
    "pc",
}


def normalize_company_name(name):
    if not name:
        return ""

    value = name.lower()

    value = re.sub(
        r"[^a-z0-9]+",
        " ",
        value,
    )

    words = [
        word
        for word in value.split()
        if word not in LEGAL_SUFFIXES
    ]

    return " ".join(words).strip()


# ============================================================
# Data loading
# ============================================================

def get_pending_apc(conn):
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
            WHERE
                source = 'APC'
                AND COALESCE(
                    entered_ai_screening,
                    FALSE
                ) = FALSE
                AND wecom_record_id IS NOT NULL
            ORDER BY id
        """)

        return cur.fetchall()


def get_existing_leads(conn):
    with conn.cursor(
        row_factory=dict_row
    ) as cur:
        cur.execute("""
            SELECT
                id,
                screening_id,
                company_name,
                source,
                wecom_record_id,
                contact_phone,
                company_website,
                company_address
            FROM lead_screening_results
            WHERE wecom_record_id IS NOT NULL
            ORDER BY id
        """)

        rows = cur.fetchall()

    index = defaultdict(list)

    for row in rows:
        key = normalize_company_name(
            row["company_name"]
        )

        if key:
            index[key].append(row)

    return index


# ============================================================
# Helpers
# ============================================================

def build_address(row):
    parts = [
        row.get("street_address"),
        row.get("city"),
        row.get("state"),
        row.get("zip_code"),
        row.get("country"),
    ]

    return ", ".join(
        str(x).strip()
        for x in parts
        if x
    ) or None


def reserve_new_lead_id(conn):
    with conn.cursor() as cur:
        cur.execute("""
            SELECT nextval(
                'lead_screening_results_id_seq'
            )
        """)

        new_id = cur.fetchone()[0]

    screening_id = (
        f"LS-{new_id:06d}"
    )

    return new_id, screening_id


# ============================================================
# WeCom payloads
# ============================================================

def build_new_ai_lead_payload(row):
    data = {
        "company_name":
            row["customer_name"],

        "source":
            "APC",

        "contact_phone":
            row["phone"],

        "company_website":
            row["website"],

        "company_address":
            build_address(row),

        "ai_screening_status":
            "pending",
    }

    clean = {
        key: value
        for key, value in data.items()
        if value is not None
    }

    return build_wecom_values(
        clean,
        {
            key: AI_FIELD_MAP[key]
            for key in clean
        },
        {
            key: AI_FIELD_TYPES[key]
            for key in clean
        },
    )


def build_apc_link_payload(
    ai_lead_record_id,
):
    data = {
        "entered_ai_screening":
            True,

        "ai_lead_record_ids": [
            ai_lead_record_id
        ],
    }

    return build_wecom_values(
        data,
        APC_FIELD_MAP,
        APC_FIELD_TYPES,
    )


# ============================================================
# PostgreSQL writes
# ============================================================

def insert_new_ai_lead(
    conn,
    *,
    new_id,
    screening_id,
    row,
    ai_record_id,
):
    address = build_address(row)

    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO lead_screening_results
                (
                    id,
                    screening_id,
                    company_name,
                    source,
                    contact_phone,
                    company_website,
                    company_address,
                    wecom_record_id,
                    sync_status,
                    ai_screening_status,
                    last_synced_at,
                    created_at,
                    updated_at
                )
            VALUES
                (
                    %s,
                    %s,
                    %s,
                    'APC',
                    %s,
                    %s,
                    %s,
                    %s,
                    'synced',
                    'pending',
                    NOW(),
                    NOW(),
                    NOW()
                )
        """, (
            new_id,
            screening_id,
            row["customer_name"],
            row["phone"],
            row["website"],
            address,
            ai_record_id,
        ))


def mark_apc_entered(
    conn,
    *,
    row_id,
    ai_record_id,
):
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE customer_candidates
            SET
                entered_ai_screening = TRUE,
                ai_lead_record_id = %s,
                updated_at = NOW()
            WHERE id = %s
        """, (
            ai_record_id,
            row_id,
        ))


def enrich_existing_ai_lead(
    conn,
    *,
    lead,
    row,
):
    """
    Only fill blank fields.
    Never overwrite existing lead data.
    """

    address = build_address(row)

    with conn.cursor() as cur:
        cur.execute("""
            UPDATE lead_screening_results
            SET
                contact_phone =
                    COALESCE(
                        contact_phone,
                        %s
                    ),

                company_website =
                    COALESCE(
                        company_website,
                        %s
                    ),

                company_address =
                    COALESCE(
                        company_address,
                        %s
                    ),

                ai_screening_status =
                    COALESCE(
                        ai_screening_status,
                        'pending'
                    ),

                updated_at = NOW()

            WHERE id = %s
        """, (
            row["phone"],
            row["website"],
            address,
            lead["id"],
        ))


# ============================================================
# Main
# ============================================================

def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--limit",
        type=int,
        default=20,
    )

    parser.add_argument(
        "--apply",
        action="store_true",
    )

    args = parser.parse_args()

    if args.apply:
        if not AI_LEAD_WEBHOOK:
            raise RuntimeError(
                "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL "
                "is not configured"
            )

        if not APC_WEBHOOK:
            raise RuntimeError(
                "WECOM_APC_CUSTOMERS_WEBHOOK_URL "
                "is not configured"
            )

    with get_connection() as conn:

        rows = get_pending_apc(conn)

        rows = rows[:args.limit]

        lead_index = get_existing_leads(
            conn
        )

        print(
            f"Pending APC customers: "
            f"{len(get_pending_apc(conn))}"
        )

        print(
            f"Processing: {len(rows)}"
        )

        print(
            "Mode: "
            + (
                "APPLY"
                if args.apply
                else "DRY RUN"
            )
        )

        print()

        matched = 0
        created = 0
        blocked = 0
        failed = 0

        for row in rows:

            key = normalize_company_name(
                row["customer_name"]
            )

            existing = (
                lead_index.get(
                    key,
                    [],
                )
            )

            print("=" * 80)

            print(
                f"APC #{row['id']} | "
                f"{row['customer_name']}"
            )

            # --------------------------------------------
            # MATCH
            # --------------------------------------------

            if len(existing) == 1:

                lead = existing[0]

                matched += 1

                print(
                    f"MATCH → "
                    f"{lead['screening_id']} "
                    f"| {lead['source']} "
                    f"| {lead['wecom_record_id']}"
                )

                if not args.apply:
                    print()
                    continue

                try:
                    apc_payload = (
                        build_apc_link_payload(
                            lead[
                                "wecom_record_id"
                            ]
                        )
                    )

                    # Update APC source table first
                    send_update_record(
                        APC_WEBHOOK,
                        row[
                            "wecom_record_id"
                        ],
                        apc_payload,
                    )

                    enrich_existing_ai_lead(
                        conn,
                        lead=lead,
                        row=row,
                    )

                    mark_apc_entered(
                        conn,
                        row_id=row["id"],
                        ai_record_id=lead[
                            "wecom_record_id"
                        ],
                    )

                    conn.commit()

                    print(
                        "SUCCESS: APC linked "
                        "to existing AI lead."
                    )

                except Exception as exc:
                    conn.rollback()
                    failed += 1

                    print(
                        f"FAILED: {exc}"
                    )

                print()
                continue

            # --------------------------------------------
            # AMBIGUOUS
            # --------------------------------------------

            if len(existing) > 1:

                blocked += 1

                print(
                    "BLOCKED: multiple AI leads "
                    "have same normalized name."
                )

                for lead in existing:
                    print(
                        f"  {lead['screening_id']} "
                        f"| {lead['company_name']} "
                        f"| {lead['source']}"
                    )

                print()
                continue

            # --------------------------------------------
            # CREATE
            # --------------------------------------------

            created += 1

            print(
                "CREATE new AI lead"
            )

            if not args.apply:
                print()
                continue

            try:
                ai_payload = (
                    build_new_ai_lead_payload(
                        row
                    )
                )

                # 1. Create AI Lead in WeCom
                ai_record_id = (
                    send_add_record(
                        AI_LEAD_WEBHOOK,
                        ai_payload,
                    )
                )

                # 2. Reserve DB ID
                new_id, screening_id = (
                    reserve_new_lead_id(
                        conn
                    )
                )

                # 3. Create DB AI lead
                insert_new_ai_lead(
                    conn,
                    new_id=new_id,
                    screening_id=screening_id,
                    row=row,
                    ai_record_id=ai_record_id,
                )

                # 4. Link APC source record
                apc_payload = (
                    build_apc_link_payload(
                        ai_record_id
                    )
                )

                send_update_record(
                    APC_WEBHOOK,
                    row[
                        "wecom_record_id"
                    ],
                    apc_payload,
                )

                # 5. Update APC PostgreSQL
                mark_apc_entered(
                    conn,
                    row_id=row["id"],
                    ai_record_id=ai_record_id,
                )

                conn.commit()

                print(
                    f"SUCCESS → "
                    f"{screening_id} "
                    f"| {ai_record_id}"
                )

                # Update local match index
                lead_index[key].append({
                    "id":
                        new_id,

                    "screening_id":
                        screening_id,

                    "company_name":
                        row[
                            "customer_name"
                        ],

                    "source":
                        "APC",

                    "wecom_record_id":
                        ai_record_id,

                    "contact_phone":
                        row["phone"],

                    "company_website":
                        row["website"],

                    "company_address":
                        build_address(row),
                })

            except Exception as exc:
                conn.rollback()
                failed += 1

                print(
                    f"FAILED: {exc}"
                )

            print()

        print("=" * 80)
        print("SUMMARY")
        print("=" * 80)

        print(
            f"Existing AI matches: "
            f"{matched}"
        )

        print(
            f"New AI leads: "
            f"{created}"
        )

        print(
            f"Blocked ambiguous: "
            f"{blocked}"
        )

        print(
            f"Failed: "
            f"{failed}"
        )


if __name__ == "__main__":
    main()
