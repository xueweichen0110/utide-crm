import os
import json
import argparse
import re
from concurrent.futures import ThreadPoolExecutor

from dotenv import load_dotenv

from app.db import get_connection
from lead_scoring import (
    PROMPT_VERSION,
    RULE_VERSION,
    SYSTEM_PROMPT,
    grade_judgement,
    judge,
)
from lead_scoring.engine import get_client
from lead_scoring.prompt import build_signal_prompt as build_user_prompt
from app.sync_engine import sync_lead_screening_results


load_dotenv()

MODEL_NAME = os.getenv("LEAD_SCREENING_MODEL")

KIMI_API_KEY = os.getenv("KIMI_API_KEY")
KIMI_BASE_URL = os.getenv("KIMI_BASE_URL")

WECOM_WEBHOOK_URL = os.getenv(
    "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL"
)



# SYSTEM_PROMPT (V4) and get_client() come from the lead_scoring package.


def fetch_signals(conn, ids):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                id,
                market_intelligence_code,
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
                signal_category,
                jurisdiction,
                raw_data,
                customer_fit_score,
                is_customer_candidate
            FROM lead_signals
            WHERE id = ANY(%s)
            ORDER BY id
            """,
            (ids,),
        )

        columns = [desc.name for desc in cur.description]

        rows = [
            dict(zip(columns, row))
            for row in cur.fetchall()
        ]

        row_by_id = {row["id"]: row for row in rows}
        return [row_by_id[row_id] for row_id in ids if row_id in row_by_id]


def fetch_top_signals(conn, limit, minimum_priority="high"):
    priority_filters = {
        "high": "LOWER(COALESCE(signal.priority_level, '')) = 'high'",
        "medium": "LOWER(COALESCE(signal.priority_level, '')) IN ('high', 'medium')",
        "any": "TRUE",
    }

    if minimum_priority not in priority_filters:
        raise ValueError(f"Unsupported minimum priority: {minimum_priority}")

    with conn.cursor() as cur:
        cur.execute(
            f"""
            WITH ranked AS (
                SELECT
                    signal.id,
                    CASE LOWER(COALESCE(signal.priority_level, ''))
                        WHEN 'high' THEN 4
                        WHEN 'medium' THEN 3
                        WHEN 'low' THEN 2
                        WHEN 'background' THEN 1
                        ELSE 0
                    END AS priority_rank,
                    CASE
                        WHEN signal.is_customer_candidate IS TRUE THEN 1
                        ELSE 0
                    END AS candidate_rank,
                    signal.customer_fit_score,
                    signal.lead_score,
                    signal.created_at,
                    ROW_NUMBER() OVER (
                        PARTITION BY REGEXP_REPLACE(
                            LOWER(BTRIM(signal.company_name)),
                            '[^a-z0-9]+', '', 'g'
                        )
                        ORDER BY
                            CASE LOWER(COALESCE(signal.priority_level, ''))
                                WHEN 'high' THEN 4
                                WHEN 'medium' THEN 3
                                WHEN 'low' THEN 2
                                WHEN 'background' THEN 1
                                ELSE 0
                            END DESC,
                            CASE
                                WHEN signal.is_customer_candidate IS TRUE
                                    THEN 1
                                ELSE 0
                            END DESC,
                            signal.customer_fit_score DESC NULLS LAST,
                            signal.lead_score DESC NULLS LAST,
                            signal.created_at DESC,
                            signal.id DESC
                    ) AS company_rank
                FROM lead_signals AS signal
                WHERE {priority_filters[minimum_priority]}
                  AND BTRIM(COALESCE(signal.company_name, '')) <> ''
                  AND NOT EXISTS (
                      SELECT 1
                      FROM wecom_customer_snapshot AS customer
                      WHERE customer.normalized_customer_name = REGEXP_REPLACE(
                              LOWER(BTRIM(signal.company_name)),
                              '[^[:alnum:]]+', '', 'g'
                            )
                  )
                  AND NOT EXISTS (
                      SELECT 1
                      FROM lead_screening_results AS result
                      WHERE REGEXP_REPLACE(
                          LOWER(BTRIM(result.company_name)),
                          '[^a-z0-9]+', '', 'g'
                      ) = REGEXP_REPLACE(
                          LOWER(BTRIM(signal.company_name)),
                          '[^a-z0-9]+', '', 'g'
                      )
                        AND LOWER(BTRIM(signal.signal_source)) = ANY (
                            STRING_TO_ARRAY(
                                LOWER(COALESCE(result.source, '')),
                                '; '
                            )
                        )
                  )
            )
            SELECT id
            FROM ranked
            WHERE company_rank = 1
            ORDER BY
                priority_rank DESC,
                candidate_rank DESC,
                customer_fit_score DESC NULLS LAST,
                lead_score DESC NULLS LAST,
                created_at DESC,
                id DESC
            LIMIT %s
            """,
            (limit,),
        )

        ids = [row[0] for row in cur.fetchall()]

    return fetch_signals(conn, ids)


def already_screened(conn, lead_signal_id, company_name):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id
            FROM lead_screening_results
            WHERE lead_signal_id = %s
               OR REGEXP_REPLACE(
                    LOWER(BTRIM(company_name)), '[^a-z0-9]+', '', 'g'
                  ) = REGEXP_REPLACE(
                    LOWER(BTRIM(%s)), '[^a-z0-9]+', '', 'g'
                  )
            LIMIT 1
            """,
            (lead_signal_id, company_name),
        )

        return cur.fetchone() is not None


def attach_signal_to_existing_screening(conn, signal):
    """Attach another market-intelligence source to one existing company row."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, screening_id, source
            FROM lead_screening_results
            WHERE REGEXP_REPLACE(
                    LOWER(BTRIM(company_name)), '[^a-z0-9]+', '', 'g'
                  ) = REGEXP_REPLACE(
                    LOWER(BTRIM(%s)), '[^a-z0-9]+', '', 'g'
                  )
            ORDER BY id
            LIMIT 1
            """,
            (signal.get("company_name"),),
        )
        existing = cur.fetchone()
        if not existing:
            return None

        source_name = (signal.get("signal_source") or "").strip()
        current_sources = [
            item.strip()
            for item in (existing[2] or "").split("; ")
            if item.strip()
        ]
        if source_name and source_name.casefold() not in {
            item.casefold() for item in current_sources
        }:
            current_sources.append(source_name)
            cur.execute(
                """
                UPDATE lead_screening_results
                SET source = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                ("; ".join(current_sources), existing[0]),
            )
            conn.commit()

        return existing[0], existing[1]


def find_existing_crm_customer(conn, company_name):
    """Return an exact normalized CRM customer match, without fuzzy guessing."""
    if not company_name or not company_name.strip():
        return None

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, customer_name, wecom_record_id
            FROM (
                SELECT id, customer_name, wecom_record_id, 1 AS source_rank
                FROM customers
                UNION ALL
                SELECT NULL::BIGINT, customer_name, NULL::TEXT, 2 AS source_rank
                FROM wecom_customer_snapshot
            ) AS crm_customer
            WHERE REGEXP_REPLACE(
                    LOWER(BTRIM(customer_name)), '[^[:alnum:]]+', '', 'g'
                  ) = REGEXP_REPLACE(
                    LOWER(BTRIM(%s)), '[^[:alnum:]]+', '', 'g'
                  )
            ORDER BY source_rank, id NULLS LAST
            LIMIT 1
            """,
            (company_name,),
        )
        return cur.fetchone()


def validate_v2_result(result):
    """Backwards-compatible shim.

    Older callers (candidate screening, exhibitor flows) pass a raw model
    judgement here. Grading is now centralised in lead_scoring, so this simply
    delegates and returns the full scoring record.
    """
    return grade_judgement(result)


def screen_signal(client, signal):
    """Model judgement + deterministic grading for one signal."""
    raw = judge(
        build_user_prompt(signal),
        client=client,
        model=MODEL_NAME or None,
        system_prompt=SYSTEM_PROMPT,
    )

    result = grade_judgement(
        raw,
        detected_product=(signal.get("product_name") or "").strip() or None,
    )

    return result


# ---------------------------------------------------------------------------
# Optional scoring columns (present only after sql/030 is applied)
# ---------------------------------------------------------------------------

SCORING_COLUMN_MAP = {
    "demand_evidence": "ai_score_demand_evidence",
    "product_fit": "ai_score_product_fit",
    "closed_customer_similarity": "ai_score_closed_customer_similarity",
    "high_value_similarity": "ai_score_high_value_similarity",
    "expected_value": "ai_score_expected_value",
    "repeat_channel": "ai_score_repeat_channel",
    "contactability": "ai_score_contactability",
}

SCORING_COLUMNS = tuple(SCORING_COLUMN_MAP.values()) + (
    "ai_suggested_tier",
    "scoring_rule_version",
    "ai_score_breakdown",
)

_scoring_column_cache = None


def available_scoring_columns(conn):
    """Return which optional scoring columns exist in this database."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'lead_screening_results'
              AND column_name = ANY(%s)
            """,
            (list(SCORING_COLUMNS),),
        )
        return {row[0] for row in cur.fetchall()}


def scoring_columns(conn):
    """Cached per process; the schema does not change mid-run."""
    global _scoring_column_cache
    if _scoring_column_cache is None:
        try:
            _scoring_column_cache = available_scoring_columns(conn)
        except Exception:
            _scoring_column_cache = set()
    return _scoring_column_cache


def save_scoring_columns(conn, row_id, result, columns):
    """Persist dimension scores, suggested tier and rule version.

    No-op when the migration has not been applied, so scoring keeps working
    against a database that predates sql/030.
    """
    if not columns or not row_id:
        return False

    scores = result.get("dimension_scores") or {}
    assignments = []
    params = []

    for key, column in SCORING_COLUMN_MAP.items():
        if column in columns:
            assignments.append(f"{column} = %s")
            params.append(scores.get(key))

    if "ai_suggested_tier" in columns:
        assignments.append("ai_suggested_tier = %s")
        params.append(result.get("ai_suggested_tier"))

    if "scoring_rule_version" in columns:
        assignments.append("scoring_rule_version = %s")
        params.append(result.get("scoring_rule_version"))

    if "ai_score_breakdown" in columns:
        assignments.append("ai_score_breakdown = %s::jsonb")
        params.append(
            json.dumps(
                {
                    "dimension_scores": scores,
                    "dimension_rationale": result.get("dimension_rationale") or {},
                    "value_breakdown": result.get("value_score_breakdown") or {},
                    "grade_reasons": result.get("grade_reasons") or [],
                    "missing_dimensions": result.get("missing_dimensions") or [],
                    "validation_warnings": result.get("validation_warnings") or [],
                    "model_suggested_tier": result.get("ai_suggested_tier"),
                    "rule_version": result.get("scoring_rule_version"),
                    "prompt_version": result.get("prompt_version"),
                },
                ensure_ascii=False,
            )
        )

    if not assignments:
        return False

    params.append(row_id)
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE lead_screening_results SET {', '.join(assignments)} WHERE id = %s",
            params,
        )
    return True


def insert_screening_result(conn, signal, result):
    crm_customer = find_existing_crm_customer(
        conn,
        signal.get("company_name"),
    )
    crm_relationship = (
        "Existing / In Progress" if crm_customer else "Unknown"
    )
    crm_customer_record_id = crm_customer[2] if crm_customer else None

    # Existing CRM customers must never receive a new-business outreach draft.
    # The CRM match is deterministic and overrides model-generated content.
    if crm_customer:
        result["ai_outreach_email_subject"] = ""
        result["ai_outreach_email_body"] = ""

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT COALESCE(MAX(id), 0) + 1
            FROM lead_screening_results
            """
        )

        next_number = cur.fetchone()[0]

        screening_id = f"LS-{next_number:06d}"

        cur.execute(
            """
            INSERT INTO lead_screening_results (
                screening_id,
                market_intelligence_code,
                company_name,
                source,
                lead_signal_id,
                screened_at,
                prompt_version,
                model_name,

                ai_customer_type,
                ai_qualification,
                ai_exact_product_match,
                ai_related_opportunity,
                ai_external_sourcing,
                ai_demand_evidence,
                ai_contactability,
                ai_commercial_fit,
                ai_lead_tier,
                ai_confidence,
                ai_priority_score,
                ai_closed_customer_similarity,
                ai_high_value_customer_similarity,
                ai_expected_value_band,
                ai_repeat_purchase_potential,
                ai_channel_value_potential,
                ai_end_customer_value_potential,
                ai_value_potential_score,
                ai_value_reasons,
                ai_attribution_confidence,
                ai_similar_customer_archetype,
                ai_similarity_reasons,
                ai_channel_role,
                ai_recommended_outreach_angle,
                ai_primary_reason,
                ai_information_gaps,
                ai_evidence,
                contact_name,
                contact_email,
                contact_phone,
                contact_whatsapp,
                linkedin_url,
                company_website,
                company_address,
                ai_outreach_email_subject,
                ai_outreach_email_body,
                crm_relationship,
                crm_customer_record_id,

                sync_status,
                created_at,
                updated_at
            )
            VALUES (
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s,
                CURRENT_TIMESTAMP,
                %s,
                %s,

                %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,

                'pending',
                CURRENT_TIMESTAMP,
                CURRENT_TIMESTAMP
            )
            RETURNING id, screening_id
            """,
            (
                screening_id,
                signal["market_intelligence_code"],
                signal["company_name"],
                signal["signal_source"],
                signal["id"],
                PROMPT_VERSION,
                MODEL_NAME,

                result.get("ai_customer_type"),
                result.get("ai_qualification"),
                result.get("ai_exact_product_match") or [],
                result.get("ai_related_opportunity") or [],
                result.get("ai_external_sourcing"),
                result.get("ai_demand_evidence"),
                result.get("ai_contactability"),
                result.get("ai_commercial_fit"),
                result.get("ai_lead_tier"),
                result.get("ai_confidence"),
                result.get("ai_priority_score"),
                result.get("ai_closed_customer_similarity"),
                result.get("ai_high_value_customer_similarity"),
                result.get("ai_expected_value_band"),
                result.get("ai_repeat_purchase_potential"),
                result.get("ai_channel_value_potential"),
                result.get("ai_end_customer_value_potential"),
                result.get("ai_value_potential_score"),
                result.get("ai_value_reasons"),
                result.get("ai_attribution_confidence"),
                result.get("ai_similar_customer_archetype"),
                result.get("ai_similarity_reasons"),
                result.get("ai_channel_role"),
                result.get("ai_recommended_outreach_angle"),
                result.get("ai_primary_reason"),
                result.get("ai_information_gaps"),
                result.get("ai_evidence"),
                result.get("contact_name"),
                result.get("contact_email"),
                result.get("contact_phone"),
                result.get("contact_whatsapp"),
                result.get("linkedin_url"),
                result.get("company_website"),
                result.get("company_address"),
                result.get("ai_outreach_email_subject"),
                result.get("ai_outreach_email_body"),
                crm_relationship,
                crm_customer_record_id,
            ),
        )

        row = cur.fetchone()

        if row:
            try:
                save_scoring_columns(conn, row[0], result, scoring_columns(conn))
            except Exception as exc:
                # Dimension detail is additive; never lose the screening row.
                print(f"  WARN: scoring columns not saved: {type(exc).__name__}: {exc}")

    conn.commit()

    return row


def main():
    parser = argparse.ArgumentParser()

    selection = parser.add_mutually_exclusive_group(required=True)

    selection.add_argument(
        "--ids",
        help="Comma-separated lead_signal IDs",
    )

    selection.add_argument(
        "--top",
        type=int,
        help="Automatically screen the top N unscreened signals",
    )

    parser.add_argument(
        "--minimum-priority",
        choices=["high", "medium", "any"],
        default="high",
        help="Minimum upstream priority used with --top (default: high)",
    )

    parser.add_argument(
        "--no-sync",
        action="store_true",
        help="Write PostgreSQL only; do not sync to WeCom",
    )

    parser.add_argument(
        "--workers",
        type=int,
        default=3,
        help="Concurrent AI requests (default: 3, maximum: 8)",
    )

    args = parser.parse_args()

    if not 1 <= args.workers <= 8:
        parser.error("--workers must be between 1 and 8")

    client = get_client()

    with get_connection() as conn:
        if args.ids:
            ids = [
                int(value.strip())
                for value in args.ids.split(",")
                if value.strip()
            ]
            signals = fetch_signals(conn, ids)
        else:
            if args.top <= 0:
                parser.error("--top must be greater than zero")
            signals = fetch_top_signals(
                conn,
                args.top,
                args.minimum_priority,
            )

        print("=" * 70)
        print(
            f"{PROMPT_VERSION} LEAD SCREENING: "
            f"{len(signals)} signals"
        )
        print("=" * 70)

        pending_signals = []
        seen_companies = set()
        for signal in signals:
            lead_signal_id = signal["id"]
            company_name = signal["company_name"]
            company_key = re.sub(r"[^a-z0-9]+", "", company_name.lower())

            if company_key in seen_companies:
                print(
                    f"[{lead_signal_id}] SKIPPED duplicate company: "
                    f"{company_name}"
                )
                continue
            seen_companies.add(company_key)

            if already_screened(conn, lead_signal_id, company_name):
                existing = attach_signal_to_existing_screening(conn, signal)
                print(
                    f"[{lead_signal_id}] ATTACHED source to existing company "
                    f"{company_name} → {existing[1] if existing else 'existing'}"
                )
                continue

            pending_signals.append(signal)

        print(
            f"Submitting {len(pending_signals)} unique companies "
            f"with {args.workers} workers..."
        )

        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = [
                executor.submit(screen_signal, client, signal)
                for signal in pending_signals
            ]

            for signal, future in zip(pending_signals, futures):
                lead_signal_id = signal["id"]
                company_name = signal["company_name"]

                print()
                print(f"[{lead_signal_id}] Screening {company_name}...")

                try:
                    result = future.result()

                    row = insert_screening_result(
                        conn,
                        signal,
                        result,
                    )

                    scores = result.get("dimension_scores") or {}
                    print(
                        f"  {row[1]} | "
                        f"Tier={result.get('ai_lead_tier')} | "
                        f"Score={result.get('ai_priority_score')} | "
                        f"Value={result.get('ai_value_potential_score')} | "
                        f"Status={result.get('ai_screening_status')} | "
                        f"Fit={result.get('ai_commercial_fit')} | "
                        f"Confidence={result.get('ai_confidence')} | "
                        f"Suggested={result.get('ai_suggested_tier') or '-'}"
                    )
                    print(
                        "  dims: "
                        + " ".join(
                            f"{key}={scores.get(key, 0)}" for key in scores
                        )
                    )
                    if result.get("grade_reasons"):
                        print(
                            "  rules: "
                            + ", ".join(result["grade_reasons"])
                        )

                except Exception as exc:
                    conn.rollback()

                    print(
                        f"  FAILED: {type(exc).__name__}: {exc}"
                    )

        if not args.no_sync:
            if not WECOM_WEBHOOK_URL:
                raise RuntimeError(
                    "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL "
                    "is not configured."
                )

            print()
            print("Syncing screening results to WeCom...")

            sync_lead_screening_results(
                conn,
                WECOM_WEBHOOK_URL,
            )

    print()
    print("=" * 70)
    print(f"{PROMPT_VERSION} FINISHED")
    print("=" * 70)


if __name__ == "__main__":
    main()
