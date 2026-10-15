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
# WeCom mapping: AI客户线索筛选
# ============================================================
LEAD_FIELD_MAP = {
    "screening_id": "fgsQL0",
    "company_name": "fPMGcR",
    "source": "fa6nzk",

    "ai_customer_type": "f5qlPA",
    "ai_qualification": "fEJbe6",

    "ai_demand_evidence": "feg0IY",
    "ai_primary_reason": "fkbEPB",
    "ai_information_gaps": "fgQyWG",
    "ai_evidence": "fwLIh1",

    "ai_lead_tier": "fpivOE",
    "ai_confidence": "fqkLQK",

    "contact_name": "fMzwKj",
    "contact_email": "fIqpFX",
    "contact_phone": "fFsimI",
    "linkedin_url": "f2vwKK",
    "company_website": "fUDmDn",
    "company_address": "faRmYD",
}

LEAD_FIELD_TYPES = {
    "screening_id": "text",
    "company_name": "text",
    "source": "text",

    "ai_customer_type": "text",
    "ai_qualification": "text",

    "ai_demand_evidence": "text",
    "ai_primary_reason": "text",
    "ai_information_gaps": "text",
    "ai_evidence": "text",

    "ai_lead_tier": "single_select",
    "ai_confidence": "single_select",

    "contact_name": "text",
    "contact_email": "email",
    "contact_phone": "phone",
    "linkedin_url": "url",
    "company_website": "url",
    "company_address": "text",
}

# ============================================================
# Company normalization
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
    "lp",
}


def normalize_company_name(name):
    if not name:
        return ""

    text = name.lower().strip()

    text = text.replace("&", " and ")

    text = re.sub(
        r"[^a-z0-9]+",
        " ",
        text,
    )

    words = [
        word
        for word in text.split()
        if word not in LEGAL_SUFFIXES
    ]

    return " ".join(words)


# ============================================================
# Load existing leads
# ============================================================

def load_existing_leads(conn):
    with conn.cursor(
        row_factory=dict_row
    ) as cur:

        cur.execute("""
            SELECT
                id,
                screening_id,
                company_name,
                source,
                wecom_record_id
            FROM lead_screening_results
            WHERE company_name IS NOT NULL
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
# Market intelligence aggregation
# ============================================================

def load_market_candidates(conn):
    """
    Group all candidate lead_signals into one row per company.

    Multiple signals from the same company become evidence
    for ONE AI lead.
    """

    with conn.cursor(
        row_factory=dict_row
    ) as cur:

        cur.execute("""
            SELECT
                company_name,

                COUNT(*) AS signal_count,

                MAX(
                    COALESCE(
                        lead_score,
                        0
                    )
                ) AS max_lead_score,

                STRING_AGG(
                    DISTINCT signal_source,
                    ', '
                    ORDER BY signal_source
                ) AS signal_sources,

                STRING_AGG(
                    DISTINCT product_name,
                    ', '
                    ORDER BY product_name
                ) AS products,

                STRING_AGG(
                    DISTINCT signal_type,
                    ', '
                    ORDER BY signal_type
                ) AS signal_types,

                STRING_AGG(
                    DISTINCT COALESCE(
                        evidence,
                        ''
                    ),
                    E'\n---\n'
                ) AS evidence_text,

                STRING_AGG(
                    DISTINCT COALESCE(
                        ai_summary,
                        ''
                    ),
                    E'\n---\n'
                ) AS ai_summary_text,

                MIN(signal_date) AS first_signal_date,
                MAX(signal_date) AS latest_signal_date

            FROM lead_signals

            WHERE
                is_customer_candidate = TRUE
                AND company_name IS NOT NULL
                AND TRIM(company_name) <> ''

            GROUP BY company_name

            ORDER BY company_name
        """)

        return cur.fetchall()


# ============================================================
# Screening ID
# ============================================================

def allocate_lead_id_and_screening_id(
    conn,
):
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

    return (
        new_id,
        screening_id,
    )


# ============================================================
# Source string helper
# ============================================================

def merge_source_text(
    existing_source,
    new_source,
):
    existing_source = (
        existing_source or ""
    ).strip()

    if not existing_source:
        return new_source

    parts = [
        item.strip()
        for item in existing_source.split(";")
        if item.strip()
    ]

    if new_source not in parts:
        parts.append(new_source)

    return "; ".join(parts)


# ============================================================
# Create new AI lead
# ============================================================
def create_new_lead(
    conn,
    *,
    company,
    webhook,
):
    (
        new_id,
        screening_id,
    ) = allocate_lead_id_and_screening_id(
        conn
    )

    company_name = company["company_name"]

    signal_sources = (
        company["signal_sources"]
        or "Market Intelligence"
    )

    products = (
        company["products"]
        or ""
    )

    signal_count = (
        company["signal_count"]
        or 0
    )

    max_score = float(
        company["max_lead_score"]
        or 0
    )

    evidence = (
        company["evidence_text"]
        or ""
    )

    ai_summary = (
        company["ai_summary_text"]
        or ""
    )

    # --------------------------------------------------------
    # MVP initial tier.
    # Later batch_score_leads.py will calculate the final score.
    # --------------------------------------------------------

    if max_score >= 90:
        tier = "A"
        confidence = "High"

    elif max_score >= 70:
        tier = "B"
        confidence = "Medium"

    else:
        tier = "C"
        confidence = "Low"

    key_evidence = (
        f"{signal_count} market intelligence signal(s); "
        f"sources: {signal_sources}; "
        f"products: {products}"
    )

    primary_reason = (
        ai_summary[:1500]
        if ai_summary
        else key_evidence
    )

    demand_evidence = (
        evidence[:1800]
        if evidence
        else key_evidence
    )

    information_gaps = (
        "Contact, procurement role, sourcing evidence "
        "and direct purchase intent may require "
        "further enrichment."
    )

    qualification = (
        "Industry sponsor / market intelligence evidence"
    )

    customer_type = (
        "Biopharma / Market Intelligence"
    )

    # --------------------------------------------------------
    # Prepare WeCom data using REAL internal field names
    # --------------------------------------------------------

    data = {
        "screening_id": screening_id,
        "company_name": company_name,
        "source": signal_sources,

        "ai_customer_type": customer_type,
        "ai_qualification": qualification,

        "ai_demand_evidence": demand_evidence,
        "ai_primary_reason": primary_reason,
        "ai_information_gaps": information_gaps,
        "ai_evidence": key_evidence,

        "ai_lead_tier": tier,
        "ai_confidence": confidence,
    }

    values = build_wecom_values(
        data,
        {
            key: LEAD_FIELD_MAP[key]
            for key in data
        },
        {
            key: LEAD_FIELD_TYPES[key]
            for key in data
        },
    )

    # --------------------------------------------------------
    # Step 1:
    # Create in WeCom
    # --------------------------------------------------------

    wecom_record_id = send_add_record(
        webhook,
        values,
    )

    # --------------------------------------------------------
    # Step 2:
    # Save the SAME entity in PostgreSQL.
    #
    # IMPORTANT:
    # Column names below are the REAL DB column names.
    # --------------------------------------------------------

    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO lead_screening_results (
                    id,
                    screening_id,
                    company_name,
                    source,

                    ai_customer_type,
                    ai_qualification,

                    ai_demand_evidence,
                    ai_primary_reason,
                    ai_information_gaps,
                    ai_evidence,

                    ai_lead_tier,
                    ai_confidence,

                    wecom_record_id,
                    sync_status,
                    last_synced_at,
                    created_at,
                    updated_at
                )
                VALUES (
                    %s, %s, %s, %s,
                    %s, %s,
                    %s, %s, %s, %s,
                    %s, %s,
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
                    company_name,
                    signal_sources,

                    customer_type,
                    qualification,

                    demand_evidence,
                    primary_reason,
                    information_gaps,
                    key_evidence,

                    tier,
                    confidence,

                    wecom_record_id,
                ),
            )

        conn.commit()

    except Exception:
        conn.rollback()

        print(
            "  WARNING: WeCom record was created, "
            "but PostgreSQL insert failed."
        )

        print(
            f"  WeCom record ID: {wecom_record_id}"
        )

        print(
            "  Do NOT rerun blindly; recover or delete "
            "the WeCom orphan first."
        )

        raise

    return {
        "id": new_id,
        "screening_id": screening_id,
        "company_name": company_name,
        "source": signal_sources,
        "wecom_record_id": wecom_record_id,
    }


# ============================================================
# Reuse existing lead
# ============================================================

def attach_to_existing_lead(
    conn,
    *,
    lead,
    company,
):
    """
    For MVP:
    do NOT create another AI lead.

    We update the source text conservatively.
    Evidence remains in lead_signals and will
    be aggregated during batch scoring.
    """

    existing_source = (
        lead.get("source")
    )

    new_sources = (
        company["signal_sources"]
        or "Market Intelligence"
    )

    merged = existing_source

    for source in [
        x.strip()
        for x in new_sources.split(",")
        if x.strip()
    ]:
        merged = merge_source_text(
            merged,
            source,
        )

    if merged != existing_source:

        with conn.cursor() as cur:

            cur.execute("""
                UPDATE lead_screening_results
                SET
                    source = %s,
                    updated_at = NOW()
                WHERE id = %s
            """, (
                merged,
                lead["id"],
            ))

        conn.commit()

    return {
        **lead,
        "source": merged,
    }


# ============================================================
# Mark source signals linked
# ============================================================

def mark_signals_linked(
    conn,
    *,
    company_name,
    lead_record_id,
):
    with conn.cursor() as cur:

        cur.execute("""
            UPDATE lead_signals
            SET
                entered_ai_screening = TRUE,
                ai_lead_record_id = %s,
                updated_at = NOW()
            WHERE
                is_customer_candidate = TRUE
                AND LOWER(TRIM(company_name))
                    = LOWER(TRIM(%s))
        """, (
            lead_record_id,
            company_name,
        ))

    conn.commit()


# ============================================================
# Main market intelligence flow
# ============================================================

def process_market_intelligence(
    conn,
    *,
    webhook,
    limit=None,
    apply=False,
):
    existing_index = (
        load_existing_leads(conn)
    )

    companies = (
        load_market_candidates(conn)
    )

    if limit is not None:
        companies = companies[:limit]

    print(
        "Candidate companies:",
        len(companies),
    )

    print(
        "Mode:",
        "APPLY" if apply else "DRY RUN",
    )

    print()

    stats = {
        "existing": 0,
        "created": 0,
        "ambiguous": 0,
        "processed": 0,
    }

    for company in companies:

        company_name = (
            company["company_name"]
        )

        key = normalize_company_name(
            company_name
        )

        matches = (
            existing_index.get(
                key,
                [],
            )
        )

        print(
            f"{company_name} | "
            f"signals={company['signal_count']} | "
            f"score={company['max_lead_score']} | "
            f"sources={company['signal_sources']}"
        )

        # ----------------------------------------------------
        # Ambiguous duplicate already exists
        # ----------------------------------------------------

        if len(matches) > 1:

            print(
                f"  AMBIGUOUS: "
                f"{len(matches)} existing AI leads"
            )

            for match in matches:
                print(
                    f"    "
                    f"{match['id']} | "
                    f"{match['screening_id']} | "
                    f"{match['source']} | "
                    f"{match['wecom_record_id']}"
                )

            stats["ambiguous"] += 1

            print()

            continue

        # ----------------------------------------------------
        # Existing canonical lead
        # ----------------------------------------------------

        if len(matches) == 1:

            lead = matches[0]

            print(
                f"  MATCH → "
                f"{lead['screening_id']} "
                f"{lead['wecom_record_id']}"
            )

            stats["existing"] += 1

            if apply:

                lead = (
                    attach_to_existing_lead(
                        conn,
                        lead=lead,
                        company=company,
                    )
                )

                mark_signals_linked(
                    conn,
                    company_name=company_name,
                    lead_record_id=(
                        lead[
                            "wecom_record_id"
                        ]
                    ),
                )

                print(
                    "  LINKED"
                )

            print()

            stats["processed"] += 1

            continue

        # ----------------------------------------------------
        # New company
        # ----------------------------------------------------

        print(
            "  CREATE NEW AI LEAD"
        )

        if apply:

            lead = create_new_lead(
                conn,
                company=company,
                webhook=webhook,
            )

            existing_index[
                key
            ].append(
                lead
            )

            mark_signals_linked(
                conn,
                company_name=company_name,
                lead_record_id=(
                    lead[
                        "wecom_record_id"
                    ]
                ),
            )

            print(
                f"  CREATED → "
                f"{lead['screening_id']} "
                f"{lead['wecom_record_id']}"
            )

        stats["created"] += 1
        stats["processed"] += 1

        print()

    print(
        "===== SUMMARY ====="
    )

    for key, value in stats.items():
        print(
            f"{key}: {value}"
        )


# ============================================================
# CLI
# ============================================================

def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--source",
        choices=[
            "market_intelligence",
        ],
        default=(
            "market_intelligence"
        ),
    )

    parser.add_argument(
        "--limit",
        type=int,
    )

    parser.add_argument(
        "--apply",
        action="store_true",
    )

    args = parser.parse_args()

    load_dotenv(".env")

    webhook = os.getenv(
        "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL"
    )

    if args.apply and not webhook:
        raise RuntimeError(
            "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL "
            "is not configured"
        )

    with get_connection() as conn:

        if (
            args.source
            == "market_intelligence"
        ):
            process_market_intelligence(
                conn,
                webhook=webhook,
                limit=args.limit,
                apply=args.apply,
            )


if __name__ == "__main__":
    main()
