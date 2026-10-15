from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
import json
import os
import re
import time

import requests
from dotenv import load_dotenv
from psycopg.rows import dict_row

from app.db import get_connection
from app.sync_engine import build_wecom_values
from app.wecom_client import send_update_record


PROMPT_VERSION = "lead-screening-v2.0"


# ============================================================
# WeCom fields
# ============================================================

WECOM_FIELD_MAP = {
    "ai_customer_type": "f5qlPA",
    "ai_qualification": "fEJbe6",
    "ai_external_sourcing": "fH6ieG",
    "ai_demand_evidence": "feg0IY",
    "ai_contactability": "fH9gJZ",
    "ai_commercial_fit": "f2cyTk",
    "ai_lead_tier": "fpivOE",
    "ai_confidence": "fqkLQK",
    "ai_primary_reason": "fkbEPB",
    "ai_information_gaps": "fgQyWG",
    "ai_evidence": "fwLIh1",
    "ai_value_potential_score": "fRQTNp",
    "ai_value_reasons": "fjkPgL",
    "ai_attribution_confidence": "fnY4K0",

    # 新字段
    "ai_screening_status": "fn4sjM",
}


WECOM_FIELD_TYPES = {
    "ai_customer_type": "text",
    "ai_qualification": "text",
    "ai_external_sourcing": "single_select",
    "ai_demand_evidence": "text",
    "ai_contactability": "text",
    "ai_commercial_fit": "single_select",
    "ai_lead_tier": "single_select",
    "ai_confidence": "single_select",
    "ai_primary_reason": "text",
    "ai_information_gaps": "text",
    "ai_evidence": "text",
    "ai_value_potential_score": "progress",
    "ai_value_reasons": "text",
    "ai_attribution_confidence": "single_select",
    "ai_screening_status": "single_select",
}


# WeCom current enums
VALID_EXTERNAL_SOURCING = {
    "Strong",
    "Medium",
    "Weak",
    "Unclear",
}

VALID_COMMERCIAL_FIT = {
    "Strong",
    "Medium",
    "Weak",
    "Unclear",
}

VALID_LEAD_TIERS = {
    "S",
    "A",
    "B",
    "C",
    "Exclude",
}

VALID_CONFIDENCE = {
    "High",
    "Medium",
    "Low",
}

VALID_STATUS = {
    "pending",
    "scored",
    "needs_review",
    "failed",
}


# ============================================================
# Helpers
# ============================================================

def normalize_company_name(name):
    if not name:
        return ""

    value = name.lower()

    value = re.sub(
        r"\b("
        r"inc|incorporated|llc|ltd|limited|"
        r"corp|corporation|company|co|plc|"
        r"private|pvt"
        r")\b",
        " ",
        value,
    )

    value = re.sub(
        r"[^a-z0-9]+",
        " ",
        value,
    )

    return " ".join(
        value.split()
    )


def shorten(value, max_length=1000):
    if value is None:
        return None

    value = str(value).strip()

    if len(value) <= max_length:
        return value

    return value[:max_length] + "..."


def clamp(value, minimum, maximum):
    try:
        value = float(value)
    except Exception:
        value = minimum

    return max(
        minimum,
        min(maximum, value),
    )


def clean_enum(
    value,
    allowed,
    fallback,
):
    if value in allowed:
        return value

    return fallback


# ============================================================
# Lead selection
# ============================================================

def get_leads(
    conn,
    *,
    limit,
    rescore=False,
    screening_id=None,
):
    with conn.cursor(
        row_factory=dict_row
    ) as cur:

        if screening_id:
            cur.execute(
                """
                SELECT *
                FROM lead_screening_results
                WHERE screening_id = %s
                LIMIT 1
                """,
                (screening_id,),
            )

            row = cur.fetchone()

            return [row] if row else []

        if rescore:
            cur.execute(
                """
                SELECT *
                FROM lead_screening_results
                WHERE wecom_record_id IS NOT NULL
                ORDER BY id
                LIMIT %s
                """,
                (limit,),
            )

        else:
            cur.execute(
                """
                SELECT *
                FROM lead_screening_results
                WHERE
                    wecom_record_id IS NOT NULL
                    AND COALESCE(
                        ai_screening_status,
                        'pending'
                    ) = 'pending'
                ORDER BY id
                LIMIT %s
                """,
                (limit,),
            )

        return cur.fetchall()


# ============================================================
# Evidence collection
# ============================================================

def get_market_signals(
    conn,
    lead,
):
    with conn.cursor(
        row_factory=dict_row
    ) as cur:

        cur.execute(
            """
            SELECT
                id,
                market_intelligence_code,
                product_name,
                company_name,
                signal_type,
                signal_source,
                source_url,
                evidence,
                ai_summary,
                signal_date,
                lead_score,
                sponsor_class,
                study_status,
                product_is_intervention,
                trial_has_us_location,
                intervention_names,
                priority_level
            FROM lead_signals
            WHERE
                ai_lead_record_id = %s

                OR (
                    %s IS NOT NULL
                    AND id = %s
                )

            ORDER BY
                lead_score DESC NULLS LAST,
                id DESC

            LIMIT 20
            """,
            (
                lead["wecom_record_id"],
                lead.get("lead_signal_id"),
                lead.get("lead_signal_id"),
            ),
        )

        return cur.fetchall()


def get_fda_503b(
    conn,
    lead,
):
    with conn.cursor(
        row_factory=dict_row
    ) as cur:

        cur.execute(
            """
            SELECT
                id,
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
                is_active
            FROM fda_503b_facilities
            WHERE ai_lead_record_id = %s
            ORDER BY id
            """,
            (
                lead["wecom_record_id"],
            ),
        )

        return cur.fetchall()


def get_apc_candidates(
    conn,
    lead,
):
    """
    Prefer explicit AI-lead relation.

    For the MVP, also fall back to normalized
    company-name matching because APC source-table
    linkage is still being completed.
    """

    with conn.cursor(
        row_factory=dict_row
    ) as cur:

        cur.execute(
            """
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
                ai_lead_record_id
            FROM customer_candidates
            WHERE source = 'APC'
            ORDER BY id
            """
        )

        rows = cur.fetchall()

    target = normalize_company_name(
        lead["company_name"]
    )

    matched = []

    for row in rows:

        if (
            row.get("ai_lead_record_id")
            == lead["wecom_record_id"]
        ):
            matched.append(row)
            continue

        candidate = normalize_company_name(
            row["customer_name"]
        )

        if (
            target
            and candidate
            and target == candidate
        ):
            matched.append(row)

    return matched[:10]


def build_evidence(
    conn,
    lead,
):
    signals = get_market_signals(
        conn,
        lead,
    )

    fda_rows = get_fda_503b(
        conn,
        lead,
    )

    apc_rows = get_apc_candidates(
        conn,
        lead,
    )

    signal_payload = []

    for row in signals:
        signal_payload.append({
            "code":
                row["market_intelligence_code"],

            "product":
                row["product_name"],

            "type":
                row["signal_type"],

            "source":
                row["signal_source"],

            "lead_score":
                (
                    float(row["lead_score"])
                    if row["lead_score"]
                    is not None
                    else None
                ),

            "sponsor_class":
                row["sponsor_class"],

            "study_status":
                row["study_status"],

            "product_is_intervention":
                row["product_is_intervention"],

            "trial_has_us_location":
                row["trial_has_us_location"],

            "evidence":
                shorten(
                    row["evidence"],
                    700,
                ),

            "url":
                row["source_url"],
        })

    fda_payload = []

    for row in fda_rows:
        fda_payload.append({
            "facility_name":
                row["facility_name"],

            "location":
                ", ".join(
                    x
                    for x in [
                        row["city"],
                        row["state"],
                    ]
                    if x
                ),

            "contact_name":
                row["contact_name"],

            "contact_phone":
                row["contact_phone"],

            "last_inspection":
                str(
                    row["last_inspection"]
                    or ""
                ),

            "form_483":
                row["form_483_issued"],

            "recall":
                row["recall_conducted"],

            "inspection_action":
                row["inspection_action"],

            "bulk_sterile":
                row["bulk_sterile"],

            "active":
                row["is_active"],
        })

    apc_payload = []

    for row in apc_rows:
        apc_payload.append({
            "apc_id":
                row["source_external_id"],

            "company_name":
                row["customer_name"],

            "location":
                ", ".join(
                    x
                    for x in [
                        row["city"],
                        row["state"],
                    ]
                    if x
                ),

            "phone":
                row["phone"],

            "website":
                row["website"],

            "source_url":
                row["source_url"],
        })

    lead_payload = {
        "screening_id":
            lead["screening_id"],

        "company_name":
            lead["company_name"],

        "primary_source":
            lead["source"],

        "crm_relationship":
            lead.get(
                "crm_relationship"
            ),

        "contact": {
            "name":
                lead.get("contact_name"),

            "email":
                lead.get("contact_email"),

            "phone":
                lead.get("contact_phone"),

            "website":
                lead.get("company_website"),

            "address":
                lead.get("company_address"),

            "linkedin":
                lead.get("linkedin_url"),
        },
    }

    return {
        "lead": lead_payload,
        "market_intelligence": signal_payload,
        "fda_503b": fda_payload,
        "apc": apc_payload,
    }


# ============================================================
# LLM
# ============================================================

SYSTEM_PROMPT = """
You are a B2B pharmaceutical market-intelligence analyst.

Evaluate whether a company is a commercially useful lead for a
peptide manufacturer/supplier selling peptide raw materials,
research-use materials, and potentially compliant pharmaceutical
ingredients to overseas customers.

Do not treat research relevance alone as customer demand.

Distinguish carefully between:
- 503A/503B compounding pharmacy
- distributor / wholesaler
- pharmaceutical company
- biotech company
- CDMO / CMO
- API manufacturer
- supplier
- competitor
- research institution / hospital / university
- telehealth / wellness provider
- other

A manufacturer or competitor may be relevant market intelligence
but may have weak external-sourcing potential.

Use only the evidence supplied. Do not invent facts, contacts,
qualifications, purchasing history, products, or regulatory status.

Return JSON only.
"""


def build_user_prompt(evidence):
    schema = {
        "ai_customer_type":
            "short customer/company type",

        "ai_qualification":
            "short regulatory/business qualification summary",

        "ai_exact_product_match":
            ["product name"],

        "ai_related_opportunity":
            ["related product/opportunity"],

        "ai_external_sourcing":
            "Strong | Medium | Weak | Unclear",

        "ai_demand_evidence":
            "concise demand evidence",

        "ai_contactability":
            "concise contactability assessment",

        "ai_commercial_fit":
            "Strong | Medium | Weak | Unclear",

        "ai_confidence":
            "High | Medium | Low",

        "ai_primary_reason":
            "main business reason",

        "ai_information_gaps":
            "important missing information",

        "ai_evidence":
            "most important supporting evidence",

        "fit_score":
            "integer 0-40",

        "intent_score":
            "integer 0-30",

        "contactability_score":
            "integer 0-20",

        "confidence_score":
            "integer 0-10",

        "ai_value_reasons":
            "short value rationale",

        "ai_attribution_confidence":
            "High | Medium | Low",

        "screening_status":
            "scored | needs_review"
    }

    return (
        "Score this company using the following framework:\n"
        "Fit = 0-40\n"
        "Intent / demand evidence = 0-30\n"
        "Contactability = 0-20\n"
        "Evidence confidence = 0-10\n\n"

        "The final total will be calculated by code.\n"
        "Use needs_review when the evidence is too thin, ambiguous, "
        "or internally conflicting for a dependable commercial judgment.\n\n"

        "Required JSON schema:\n"
        + json.dumps(
            schema,
            ensure_ascii=False,
            indent=2,
        )
        + "\n\nEvidence:\n"
        + json.dumps(
            evidence,
            ensure_ascii=False,
            default=str,
            indent=2,
        )
    )


def call_llm(evidence):
    base_url = os.getenv(
        "KIMI_BASE_URL"
    )

    api_key = os.getenv(
        "KIMI_API_KEY"
    )

    model = os.getenv(
        "LEAD_SCREENING_MODEL"
    )

    if not base_url:
        raise RuntimeError(
            "KIMI_BASE_URL is not configured"
        )

    if not api_key:
        raise RuntimeError(
            "KIMI_API_KEY is not configured"
        )

    if not model:
        raise RuntimeError(
            "LEAD_SCREENING_MODEL is not configured"
        )

    api_url = (
        base_url.rstrip("/")
        + "/chat/completions"
    )

    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": build_user_prompt(
                    evidence
                ),
            },
        ],
    }

    response = requests.post(
        api_url,
        headers={
            "Authorization":
                f"Bearer {api_key}",

            "Content-Type":
                "application/json",
        },
        json=payload,
        timeout=(10, 90),
    )

    if response.status_code >= 400:
        print()
        print(
            "KIMI STATUS:",
            response.status_code,
        )

        print(
            "KIMI RESPONSE:",
            response.text[:5000],
        )

        print()

        response.raise_for_status()

    payload = response.json()

    try:
        content = (
            payload["choices"][0]
            ["message"]["content"]
        )

    except Exception:
        print(
            "Unexpected Kimi response:"
        )

        print(
            json.dumps(
                payload,
                ensure_ascii=False,
                indent=2,
            )[:5000]
        )

        raise

    return parse_json_response(
        content
    )


def parse_json_response(content):
    content = (
        content
        .strip()
    )

    if content.startswith("```"):

        content = re.sub(
            r"^```(?:json)?\s*",
            "",
            content,
        )

        content = re.sub(
            r"\s*```$",
            "",
            content,
        )

    try:
        return json.loads(
            content
        )

    except json.JSONDecodeError:

        match = re.search(
            r"\{.*\}",
            content,
            re.S,
        )

        if not match:
            raise

        return json.loads(
            match.group(0)
        )


# ============================================================
# Score normalization
# ============================================================

def normalize_result(raw):
    fit = int(
        round(
            clamp(
                raw.get(
                    "fit_score",
                    0,
                ),
                0,
                40,
            )
        )
    )

    intent = int(
        round(
            clamp(
                raw.get(
                    "intent_score",
                    0,
                ),
                0,
                30,
            )
        )
    )

    contactability = int(
        round(
            clamp(
                raw.get(
                    "contactability_score",
                    0,
                ),
                0,
                20,
            )
        )
    )

    confidence_score = int(
        round(
            clamp(
                raw.get(
                    "confidence_score",
                    0,
                ),
                0,
                10,
            )
        )
    )

    total = (
        fit
        + intent
        + contactability
        + confidence_score
    )

    commercial_fit = clean_enum(
        raw.get(
            "ai_commercial_fit"
        ),
        VALID_COMMERCIAL_FIT,
        "Unclear",
    )

    external_sourcing = clean_enum(
        raw.get(
            "ai_external_sourcing"
        ),
        VALID_EXTERNAL_SOURCING,
        "Unclear",
    )

    ai_confidence = clean_enum(
        raw.get(
            "ai_confidence"
        ),
        VALID_CONFIDENCE,
        "Low",
    )

    attribution_confidence = (
        clean_enum(
            raw.get(
                "ai_attribution_confidence"
            ),
            VALID_CONFIDENCE,
            "Low",
        )
    )

    requested_status = raw.get(
        "screening_status"
    )

    if requested_status not in {
        "scored",
        "needs_review",
    }:
        requested_status = "needs_review"

    # Force low-confidence results into human review.
    if (
        ai_confidence == "Low"
        or confidence_score <= 3
    ):
        status = "needs_review"
    else:
        status = requested_status

    # Deterministic lead tier.
    # LLM does not directly control the tier.
    if (
        commercial_fit == "Weak"
        and external_sourcing == "Weak"
        and total < 55
    ):
        tier = "Exclude"

    elif total >= 90:
        tier = "S"

    elif total >= 75:
        tier = "A"

    elif total >= 55:
        tier = "B"

    elif total >= 35:
        tier = "C"

    else:
        tier = "Exclude"

    exact_products = (
        raw.get(
            "ai_exact_product_match"
        )
        or []
    )

    related = (
        raw.get(
            "ai_related_opportunity"
        )
        or []
    )

    if not isinstance(
        exact_products,
        list,
    ):
        exact_products = [
            str(exact_products)
        ]

    if not isinstance(
        related,
        list,
    ):
        related = [
            str(related)
        ]

    return {
        "ai_customer_type":
            shorten(
                raw.get(
                    "ai_customer_type"
                ),
                500,
            ),

        "ai_qualification":
            shorten(
                raw.get(
                    "ai_qualification"
                ),
                1000,
            ),

        "ai_exact_product_match":
            ", ".join(
                str(x)
                for x in exact_products
                if x
            ),

        "ai_related_opportunity":
            ", ".join(
                str(x)
                for x in related
                if x
            ),

        "ai_external_sourcing":
            external_sourcing,

        "ai_demand_evidence":
            shorten(
                raw.get(
                    "ai_demand_evidence"
                ),
                2000,
            ),

        "ai_contactability":
            shorten(
                raw.get(
                    "ai_contactability"
                ),
                1000,
            ),

        "ai_commercial_fit":
            commercial_fit,

        "ai_lead_tier":
            tier,

        "ai_confidence":
            ai_confidence,

        "ai_primary_reason":
            shorten(
                raw.get(
                    "ai_primary_reason"
                ),
                2000,
            ),

        "ai_information_gaps":
            shorten(
                raw.get(
                    "ai_information_gaps"
                ),
                2000,
            ),

        "ai_evidence":
            shorten(
                raw.get(
                    "ai_evidence"
                ),
                3000,
            ),

        "fit_score":
            fit,

        "intent_score":
            intent,

        "contactability_score":
            contactability,

        "confidence_score":
            confidence_score,

        "priority_score":
            total,

        "ai_value_reasons":
            shorten(
                raw.get(
                    "ai_value_reasons"
                ),
                2000,
            ),

        "ai_attribution_confidence":
            attribution_confidence,

        "ai_screening_status":
            status,
    }


# ============================================================
# WeCom
# ============================================================

def build_wecom_payload(result):
    data = {
        "ai_customer_type":
            result[
                "ai_customer_type"
            ],

        "ai_qualification":
            result[
                "ai_qualification"
            ],

        "ai_external_sourcing":
            result[
                "ai_external_sourcing"
            ],

        "ai_demand_evidence":
            result[
                "ai_demand_evidence"
            ],

        "ai_contactability":
            result[
                "ai_contactability"
            ],

        "ai_commercial_fit":
            result[
                "ai_commercial_fit"
            ],

        "ai_lead_tier":
            result[
                "ai_lead_tier"
            ],

        "ai_confidence":
            result[
                "ai_confidence"
            ],

        "ai_primary_reason":
            result[
                "ai_primary_reason"
            ],

        "ai_information_gaps":
            result[
                "ai_information_gaps"
            ],

        "ai_evidence":
            result[
                "ai_evidence"
            ],

        # WeCom progress = 0 to 1
        "ai_value_potential_score":
            result[
                "priority_score"
            ] / 100.0,

        "ai_value_reasons":
            result[
                "ai_value_reasons"
            ],

        "ai_attribution_confidence":
            result[
                "ai_attribution_confidence"
            ],

        "ai_screening_status":
            result[
                "ai_screening_status"
            ],
    }

    data = {
        key: value
        for key, value
        in data.items()
        if value is not None
    }

    return build_wecom_values(
        data,
        {
            key:
                WECOM_FIELD_MAP[key]
            for key in data
        },
        {
            key:
                WECOM_FIELD_TYPES[key]
            for key in data
        },
    )


def update_wecom_status(
    webhook,
    lead,
    status,
):
    if not lead.get(
        "wecom_record_id"
    ):
        return

    payload = (
        build_wecom_values(
            {
                "ai_screening_status":
                    status
            },
            {
                "ai_screening_status":
                    WECOM_FIELD_MAP[
                        "ai_screening_status"
                    ]
            },
            {
                "ai_screening_status":
                    "single_select"
            },
        )
    )

    send_update_record(
        webhook,
        lead[
            "wecom_record_id"
        ],
        payload,
    )


# ============================================================
# PostgreSQL write
# ============================================================

def save_result(
    conn,
    lead,
    result,
):
    model = os.getenv(
        "LEAD_SCREENING_MODEL"
    )

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE lead_screening_results
            SET
                prompt_version = %s,
                model_name = %s,

                ai_customer_type = %s,
                ai_qualification = %s,
                ai_exact_product_match = %s,
                ai_related_opportunity = %s,
                ai_external_sourcing = %s,
                ai_demand_evidence = %s,
                ai_contactability = %s,
                ai_commercial_fit = %s,
                ai_lead_tier = %s,
                ai_confidence = %s,
                ai_primary_reason = %s,
                ai_information_gaps = %s,
                ai_evidence = %s,

                ai_priority_score = %s,
                ai_value_potential_score = %s,
                ai_value_reasons = %s,
                ai_attribution_confidence = %s,

                ai_screening_status = %s,
                screened_at = NOW(),
                updated_at = NOW(),
                sync_error = NULL

            WHERE id = %s
            """,
            (
                PROMPT_VERSION,
                model,

                result[
                    "ai_customer_type"
                ],

                result[
                    "ai_qualification"
                ],

                result[
                    "ai_exact_product_match"
                ],

                result[
                    "ai_related_opportunity"
                ],

                result[
                    "ai_external_sourcing"
                ],

                result[
                    "ai_demand_evidence"
                ],

                result[
                    "ai_contactability"
                ],

                result[
                    "ai_commercial_fit"
                ],

                result[
                    "ai_lead_tier"
                ],

                result[
                    "ai_confidence"
                ],

                result[
                    "ai_primary_reason"
                ],

                result[
                    "ai_information_gaps"
                ],

                result[
                    "ai_evidence"
                ],

                result[
                    "priority_score"
                ],

                result[
                    "priority_score"
                ],

                result[
                    "ai_value_reasons"
                ],

                result[
                    "ai_attribution_confidence"
                ],

                result[
                    "ai_screening_status"
                ],

                lead["id"],
            ),
        )


def mark_failed(
    conn,
    lead,
    error,
):
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE lead_screening_results
            SET
                ai_screening_status =
                    'failed',

                sync_error = %s,
                updated_at = NOW()

            WHERE id = %s
            """,
            (
                str(error)[:2000],
                lead["id"],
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
    )

    parser.add_argument(
        "--apply",
        action="store_true",
    )

    parser.add_argument(
        "--rescore",
        action="store_true",
        help=(
            "Re-score leads even if they are "
            "already scored."
        ),
    )

    parser.add_argument(
        "--screening-id",
        help=(
            "Process one specific LS-xxxxxx "
            "record."
        ),
    )

    parser.add_argument(
        "--sleep",
        type=float,
        default=0.5,
        help=(
            "Seconds between model calls."
        ),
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

        leads = get_leads(
            conn,
            limit=args.limit,
            rescore=args.rescore,
            screening_id=args.screening_id,
        )

        print(
            f"Leads selected: "
            f"{len(leads)}"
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
            "Rescore: "
            + (
                "YES"
                if args.rescore
                else "NO"
            )
        )

        print()

        scored = 0
        review = 0
        failed = 0

        for index, lead in enumerate(
            leads,
            start=1,
        ):

            print("=" * 80)

            print(
                f"{index}/{len(leads)} | "
                f"{lead['screening_id']} | "
                f"{lead['company_name']}"
            )

            print(
                f"Current status: "
                f"{lead.get('ai_screening_status')}"
            )

            try:

                evidence = build_evidence(
                    conn,
                    lead,
                )

                print(
                    "Evidence: "
                    f"{len(evidence['market_intelligence'])} "
                    "market signals | "
                    f"{len(evidence['fda_503b'])} "
                    "FDA503B | "
                    f"{len(evidence['apc'])} "
                    "APC"
                )

                raw = call_llm(
                    evidence
                )

                result = normalize_result(
                    raw
                )

                print(
                    f"Score: "
                    f"{result['priority_score']}"
                )

                print(
                    f"Tier: "
                    f"{result['ai_lead_tier']}"
                )

                print(
                    f"Type: "
                    f"{result['ai_customer_type']}"
                )

                print(
                    f"Commercial fit: "
                    f"{result['ai_commercial_fit']}"
                )

                print(
                    f"External sourcing: "
                    f"{result['ai_external_sourcing']}"
                )

                print(
                    f"Confidence: "
                    f"{result['ai_confidence']}"
                )

                print(
                    f"Status: "
                    f"{result['ai_screening_status']}"
                )

                print(
                    f"Reason: "
                    f"{result['ai_primary_reason']}"
                )

                if not args.apply:
                    print(
                        "DRY RUN: no data written."
                    )

                    print()

                    time.sleep(
                        args.sleep
                    )

                    continue

                # WeCom first
                wecom_values = (
                    build_wecom_payload(
                        result
                    )
                )

                send_update_record(
                    webhook,
                    lead[
                        "wecom_record_id"
                    ],
                    wecom_values,
                )

                # PostgreSQL second
                save_result(
                    conn,
                    lead,
                    result,
                )

                conn.commit()

                if (
                    result[
                        "ai_screening_status"
                    ]
                    == "scored"
                ):
                    scored += 1

                else:
                    review += 1

                print(
                    "SUCCESS"
                )

            except Exception as exc:

                conn.rollback()

                failed += 1

                print(
                    f"FAILED: "
                    f"{type(exc).__name__}: "
                    f"{exc}"
                )

                if args.apply:

                    try:

                        update_wecom_status(
                            webhook,
                            lead,
                            "failed",
                        )

                        mark_failed(
                            conn,
                            lead,
                            exc,
                        )

                        conn.commit()

                    except Exception as status_exc:

                        conn.rollback()

                        print(
                            "FAILED to record "
                            "failure status: "
                            f"{status_exc}"
                        )

            print()

            time.sleep(
                args.sleep
            )

        print("=" * 80)
        print("SUMMARY")
        print("=" * 80)

        print(
            f"Scored: "
            f"{scored}"
        )

        print(
            f"Needs review: "
            f"{review}"
        )

        print(
            f"Failed: "
            f"{failed}"
        )


if __name__ == "__main__":
    main()
