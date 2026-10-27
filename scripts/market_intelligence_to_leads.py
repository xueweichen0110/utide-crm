from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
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
# WeCom: AI客户线索筛选 fields
# ============================================================

LEAD_FIELD_MAP = {
    "market_intelligence_code": "fgsQL0",   # 统一市场情报ID
    "market_intelligence_records": "fyRHzv", # 关联市场情报
    "company_name": "fPMGcR",               # 公司名称
    "source": "fa6nzk",                     # 来源
}

LEAD_FIELD_TYPES = {
    "market_intelligence_code": "text",
    "market_intelligence_records": "two_way_link_records",
    "company_name": "text",
    "source": "text",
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
    "plc",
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
# Load eligible market-intelligence signals
# ============================================================

def get_pending_signals(
    conn,
    *,
    min_lead_score,
):
    with conn.cursor(
        row_factory=dict_row
    ) as cur:

        cur.execute(
            """
            SELECT
                id,
                product_name,
                company_name,
                signal_type,
                signal_source,
                source_record_id,
                source_url,
                evidence,
                ai_summary,
                signal_date,
                confidence,
                lead_score,
                country_region,
                sponsor_class,
                study_status,
                product_is_intervention,
                trial_has_us_location,
                intervention_names,
                priority_level,
                wecom_record_id,
                customer_fit_score,
                market_intelligence_code,
                entered_ai_screening,
                ai_lead_record_id,
                created_at
            FROM lead_signals
            WHERE
                entered_ai_screening = FALSE
                AND company_name IS NOT NULL
                AND TRIM(company_name) <> ''
                AND wecom_record_id IS NOT NULL
                AND COALESCE(lead_score, 0) >= %s

                AND (
                    (
                        signal_source = 'clinicaltrials.gov'
                        AND sponsor_class = 'INDUSTRY'
                    )

                    OR signal_source IN (
                        'openFDA_NDC',
                        'openFDA_Label'
                    )

                    OR (
                        signal_source NOT IN (
                            'clinicaltrials.gov',
                            'openFDA_NDC',
                            'openFDA_Label'
                        )
                        AND COALESCE(lead_score, 0) >= 50
                    )
                )
            ORDER BY
                company_name,
                customer_fit_score DESC NULLS LAST,
                id DESC
            """,
            (min_lead_score,),
        )

        return cur.fetchall()


# ============================================================
# Existing AI lead index
# ============================================================

def get_existing_leads(conn):
    with conn.cursor(
        row_factory=dict_row
    ) as cur:

        cur.execute(
            """
            SELECT
                id,
                screening_id,
                company_name,
                source,
                wecom_record_id,
                market_intelligence_code,
                lead_signal_id
            FROM lead_screening_results
            WHERE wecom_record_id IS NOT NULL
            ORDER BY id
            """
        )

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
# Group signals by company
# ============================================================

def group_signals(signals):
    grouped = defaultdict(list)

    for signal in signals:
        key = normalize_company_name(
            signal["company_name"]
        )

        if key:
            grouped[key].append(signal)

    return grouped


def representative_signal(signals):
    """
    Highest customer_fit_score wins.
    Tie-breaker: newest DB id.
    """
    return max(
        signals,
        key=lambda x: (
            float(
                x["lead_score"]
                or 0
            ),
            x["id"],
        ),
    )


# ============================================================
# Generate new screening id
# ============================================================

def reserve_new_lead_id(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT nextval(
                'lead_screening_results_id_seq'
            )
            """
        )

        new_id = cur.fetchone()[0]

    screening_id = (
        f"LS-{new_id:06d}"
    )

    return new_id, screening_id


# ============================================================
# Payload
# ============================================================

def build_new_lead_payload(signal):
    data = {
        "market_intelligence_code":
            signal["market_intelligence_code"],

        "market_intelligence_records": [
            signal["wecom_record_id"]
        ],

        "company_name":
            signal["company_name"],

        "source":
            "Market Intelligence",
    }

    return build_wecom_values(
        data,
        LEAD_FIELD_MAP,
        LEAD_FIELD_TYPES,
    )


def build_existing_lead_relation_payload(
    signal,
):
    """
    MVP:
    Attach the representative market-intelligence
    record to an existing AI lead.

    We intentionally do NOT overwrite the lead's
    original source.
    """

    data = {
        "market_intelligence_code":
            signal["market_intelligence_code"],

        "market_intelligence_records": [
            signal["wecom_record_id"]
        ],
    }

    return build_wecom_values(
        data,
        {
            "market_intelligence_code":
                LEAD_FIELD_MAP[
                    "market_intelligence_code"
                ],
            "market_intelligence_records":
                LEAD_FIELD_MAP[
                    "market_intelligence_records"
                ],
        },
        {
            "market_intelligence_code":
                "text",
            "market_intelligence_records":
                "two_way_link_records",
        },
    )


# ============================================================
# PostgreSQL updates
# ============================================================

def mark_signals_entered(
    conn,
    signals,
    lead_record_id,
):
    ids = [
        signal["id"]
        for signal in signals
    ]

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE lead_signals
            SET
                entered_ai_screening = TRUE,
                ai_lead_record_id = %s,
                updated_at = NOW()
            WHERE id = ANY(%s)
            """,
            (
                lead_record_id,
                ids,
            ),
        )


def attach_market_intelligence_to_existing_lead(
    conn,
    *,
    lead,
    representative,
):
    """
    Keep existing source, but record the representative
    market-intelligence evidence locally.
    """

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE lead_screening_results
            SET
                lead_signal_id =
                    COALESCE(
                        lead_signal_id,
                        %s
                    ),

                market_intelligence_code =
                    COALESCE(
                        market_intelligence_code,
                        %s
                    ),

                updated_at = NOW()

            WHERE id = %s
            """,
            (
                representative["id"],
                representative[
                    "market_intelligence_code"
                ],
                lead["id"],
            ),
        )


def insert_new_lead(
    conn,
    *,
    new_id,
    screening_id,
    representative,
    lead_record_id,
):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO lead_screening_results
                (
                    id,
                    screening_id,
                    company_name,
                    source,
                    lead_signal_id,
                    market_intelligence_code,
                    wecom_record_id,
                    sync_status,
                    last_synced_at,
                    created_at,
                    updated_at
                )
            VALUES
                (
                    %s,
                    %s,
                    %s,
                    'Market Intelligence',
                    %s,
                    %s,
                    %s,
                    'synced',
                    NOW(),
                    NOW(),
                    NOW()
                )
            """,
            (
                new_id,
                screening_id,
                representative[
                    "company_name"
                ],
                representative["id"],
                representative[
                    "market_intelligence_code"
                ],
                lead_record_id,
            ),
        )


# ============================================================
# Main
# ============================================================

def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help=(
            "Maximum number of unique companies "
            "to process."
        ),
    )

    parser.add_argument(
        "--min-lead-score",
        type=float,
        default=40,
        help="Minimum lead_signals.lead_score required to enter AI screening.",
    )    

    parser.add_argument(
        "--apply",
        action="store_true",
    )

    args = parser.parse_args()

    load_dotenv(".env")

    import os

    webhook = os.getenv(
        "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL"
    )

    if args.apply and not webhook:
        raise RuntimeError(
            "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL "
            "is not configured"
        )

    with get_connection() as conn:

        signals = get_pending_signals(
            conn,
            min_lead_score=args.min_lead_score,
        )

        grouped = group_signals(
            signals
        )

        company_items = list(
            grouped.items()
        )

        company_items = (
            company_items[:args.limit]
        )

        lead_index = get_existing_leads(
            conn
        )

        print(
            f"Eligible signals: {len(signals)}"
        )

        print(
            f"Unique companies pending: "
            f"{len(grouped)}"
        )

        print(
            f"Processing companies: "
            f"{len(company_items)}"
        )

        print(
            "Mode: "
            + (
                "APPLY"
                if args.apply
                else "DRY RUN"
            )
        )

        print(
            f"Minimum lead score: "
            f"{args.min_lead_score}"
        )

        print()

        created = 0
        matched = 0
        blocked = 0

        for key, company_signals in (
            company_items
        ):

            representative = (
                representative_signal(
                    company_signals
                )
            )

            company_name = (
                representative[
                    "company_name"
                ]
            )

            existing = (
                lead_index.get(
                    key,
                    [],
                )
            )

            print("=" * 80)

            print(
                f"{company_name}"
            )

            print(
                f"  qualifying signals: "
                f"{len(company_signals)}"
            )

            print(
                f"  representative: "
                f"{representative['market_intelligence_code']}"
            )

            print(
                f"  product: "
                f"{representative['product_name']}"
            )

            print(
                f"  signal source: "
                f"{representative['signal_source']}"
            )

            print(
                f"  lead score: "
                f"{representative['lead_score']}"   
            )

            # ------------------------------------------------
            # Existing AI lead
            # ------------------------------------------------

            if len(existing) == 1:

                lead = existing[0]

                print(
                    f"  MATCH → "
                    f"{lead['screening_id']} "
                    f"| {lead['source']} "
                    f"| {lead['wecom_record_id']}"
                )

                matched += 1

                if not args.apply:
                    print()
                    continue

                try:
                    payload = (
                        build_existing_lead_relation_payload(
                            representative
                        )
                    )

                    # Update WeCom first.
                    send_update_record(
                        webhook,
                        lead[
                            "wecom_record_id"
                        ],
                        payload,
                    )

                    attach_market_intelligence_to_existing_lead(
                        conn,
                        lead=lead,
                        representative=representative,
                    )

                    mark_signals_entered(
                        conn,
                        company_signals,
                        lead[
                            "wecom_record_id"
                        ],
                    )

                    conn.commit()

                    print(
                        "  SUCCESS: existing "
                        "AI lead linked."
                    )

                except Exception as exc:
                    conn.rollback()

                    print(
                        f"  FAILED: {exc}"
                    )

                print()
                continue

            # ------------------------------------------------
            # Ambiguous existing company
            # ------------------------------------------------

            if len(existing) > 1:

                blocked += 1

                print(
                    "  BLOCKED: multiple AI leads "
                    "have the same normalized name."
                )

                for lead in existing:
                    print(
                        f"    {lead['screening_id']} "
                        f"| {lead['company_name']} "
                        f"| {lead['source']}"
                    )

                print()
                continue

            # ------------------------------------------------
            # New AI lead
            # ------------------------------------------------

            print(
                "  CREATE new AI lead"
            )

            created += 1

            if not args.apply:
                print()
                continue

            try:
                payload = (
                    build_new_lead_payload(
                        representative
                    )
                )

                # First create WeCom row.
                lead_record_id = (
                    send_add_record(
                        webhook,
                        payload,
                    )
                )

                # Then reserve DB id/screening id.
                new_id, screening_id = (
                    reserve_new_lead_id(
                        conn
                    )
                )

                insert_new_lead(
                    conn,
                    new_id=new_id,
                    screening_id=screening_id,
                    representative=representative,
                    lead_record_id=lead_record_id,
                )

                mark_signals_entered(
                    conn,
                    company_signals,
                    lead_record_id,
                )

                conn.commit()

                print(
                    f"  SUCCESS → "
                    f"{screening_id} "
                    f"| {lead_record_id}"
                )

                # Keep index current so another company
                # in same run cannot recreate it.
                lead_index[key].append({
                    "id": new_id,
                    "screening_id":
                        screening_id,
                    "company_name":
                        company_name,
                    "source":
                        "Market Intelligence",
                    "wecom_record_id":
                        lead_record_id,
                    "market_intelligence_code":
                        representative[
                            "market_intelligence_code"
                        ],
                    "lead_signal_id":
                        representative["id"],
                })

            except Exception as exc:
                conn.rollback()

                print(
                    f"  FAILED: {exc}"
                )

            print()

        print("=" * 80)
        print("SUMMARY")
        print("=" * 80)

        print(
            f"Existing AI lead matches: "
            f"{matched}"
        )

        print(
            f"New AI leads: {created}"
        )

        print(
            f"Blocked ambiguous: {blocked}"
        )


if __name__ == "__main__":
    main()
