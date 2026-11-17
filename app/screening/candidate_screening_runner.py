from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os

from dotenv import load_dotenv
from psycopg.rows import dict_row

from app.db import get_connection
from app.screening.lead_screening_runner import (
    MODEL_NAME,
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    get_client,
    save_scoring_columns,
    scoring_columns,
    validate_v2_result,
)
from app.sync_engine import sync_candidate_screening_results


load_dotenv()

WECOM_WEBHOOK_URL = os.getenv("WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL")


def fetch_candidates(conn, ids=None, limit=None):
    filters = [
        "result.id IS NULL",
        """NOT EXISTS (
            SELECT 1
            FROM wecom_customer_snapshot AS crm
            WHERE crm.normalized_customer_name = REGEXP_REPLACE(
                LOWER(BTRIM(candidate.customer_name)),
                '[^[:alnum:]]+', '', 'g'
            )
        )""",
    ]
    params = []

    if ids:
        filters.append("candidate.id = ANY(%s)")
        params.append(ids)

    query = f"""
        SELECT candidate.*
        FROM customer_candidates AS candidate
        LEFT JOIN lead_screening_results AS result
            ON result.customer_candidate_id = candidate.id
        WHERE {' AND '.join(filters)}
        ORDER BY candidate.id
    """

    if limit is not None:
        query += " LIMIT %s"
        params.append(limit)

    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(query, params)
        return cursor.fetchall()


def candidate_code(candidate):
    return f"{candidate['source']}-{candidate['source_external_id']}"


def build_candidate_prompt(candidate):
    crm_relationship = (
        "Existing customer"
        if candidate.get("crm_customer_id")
        else "Unknown"
    )

    return f"""
Evaluate this discovered company as a potential Utide customer.

This record comes from a public customer-discovery directory, not from a
product-specific market-intelligence signal. Do not invent peptide demand or
named product matches. Return empty arrays for ai_exact_product_match and
ai_related_opportunity unless a named product is explicitly present below.

Candidate code: {candidate_code(candidate)}
Company: {candidate['customer_name']}
Discovery source: {candidate['source']}
Address: {candidate.get('street_address')}, {candidate.get('city')}, {candidate.get('state')} {candidate.get('zip_code')}
Country: {candidate.get('country')}
Phone: {candidate.get('phone')}
Website: {candidate.get('website')}
Directory distance: {candidate.get('distance')}
Source query: {candidate.get('source_query')}
Source URL: {candidate.get('source_url')}
Collected at: {candidate.get('collected_at')}
CRM relationship from deterministic matching: {crm_relationship}

Important evaluation guidance:
1. APC directory membership is evidence that the company is associated with
   compounding pharmacy activity, but it is not direct purchasing evidence.
2. Score contactability using the supplied website, phone and address.
3. Lower confidence where no website or independent business evidence exists.
4. Put a concise summary of the supplied company profile in ai_evidence so a
   human reviewer can see the address, website and phone in the current table.
5. Set crm_relationship to exactly "{crm_relationship}".
"""


def screen_candidate(client, candidate):
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_candidate_prompt(candidate)},
        ],
    )
    text = response.choices[0].message.content.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:].strip()

    result = json.loads(text)
    result["ai_exact_product_match"] = []
    result["ai_related_opportunity"] = []
    result["crm_relationship"] = (
        "Existing customer" if candidate.get("crm_customer_id") else "Unknown"
    )
    if candidate.get("crm_customer_id"):
        result["ai_outreach_email_subject"] = ""
        result["ai_outreach_email_body"] = ""
    result["contact_phone"] = candidate.get("phone") or ""
    result.setdefault("contact_whatsapp", "")
    result.setdefault("linkedin_url", "")
    result["company_website"] = candidate.get("website") or ""
    result["company_address"] = ", ".join(
        str(value).strip()
        for value in [
            candidate.get("street_address"), candidate.get("city"),
            candidate.get("state"), candidate.get("zip_code"),
            candidate.get("country"),
        ]
        if value and str(value).strip()
    )
    result["company_latitude"] = candidate.get("latitude")
    result["company_longitude"] = candidate.get("longitude")
    return validate_v2_result(result)


def save_result(conn, candidate, result):
    profile = " | ".join(
        value for value in [
            candidate.get("street_address"),
            " ".join(filter(None, [candidate.get("city"), candidate.get("state"), candidate.get("zip_code")])),
            candidate.get("phone"),
            candidate.get("website"),
        ] if value
    )
    evidence = result.get("ai_evidence") or ""
    if profile and profile not in evidence:
        evidence = f"{evidence}\nCandidate profile: {profile}".strip()

    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT result.id, result.screening_id, result.source
            FROM lead_screening_results AS result
            LEFT JOIN customer_candidates AS existing_candidate
                ON existing_candidate.id = result.customer_candidate_id
            WHERE REGEXP_REPLACE(
                    LOWER(BTRIM(result.company_name)), '[^a-z0-9]+', '', 'g'
                  ) = REGEXP_REPLACE(
                    LOWER(BTRIM(%s)), '[^a-z0-9]+', '', 'g'
                  )
              AND (
                    result.customer_candidate_id IS NULL
                    OR (
                        BTRIM(COALESCE(existing_candidate.phone, '')) <> ''
                        AND existing_candidate.phone = %s
                    )
                    OR (
                        BTRIM(COALESCE(existing_candidate.website, '')) <> ''
                        AND LOWER(existing_candidate.website) = LOWER(%s)
                    )
                  )
            ORDER BY result.id
            LIMIT 1
            """,
            (
                candidate["customer_name"],
                candidate.get("phone"),
                candidate.get("website"),
            ),
        )
        existing = cursor.fetchone()
        if existing:
            sources = [
                item.strip()
                for item in (existing[2] or "").split("; ")
                if item.strip()
            ]
            source_name = candidate.get("source") or ""
            if source_name and source_name.casefold() not in {
                item.casefold() for item in sources
            }:
                sources.append(source_name)
            cursor.execute(
                """
                UPDATE lead_screening_results
                SET source = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                ("; ".join(sources), existing[0]),
            )
            cursor.execute(
                """
                UPDATE customer_candidates
                SET qualification_status = 'screened',
                    qualification_score = %s,
                    qualification_reason = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (
                    result.get("ai_priority_score"),
                    f"Merged into {existing[1]}: {result.get('ai_primary_reason')}",
                    candidate["id"],
                ),
            )
            conn.commit()
            return existing[0], existing[1]

        cursor.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM lead_screening_results")
        screening_id = f"LS-{cursor.fetchone()[0]:06d}"
        cursor.execute(
            """
            INSERT INTO lead_screening_results (
                screening_id, market_intelligence_code, company_name, source,
                lead_signal_id, customer_candidate_id, screened_at,
                prompt_version, model_name, ai_customer_type, ai_qualification,
                ai_exact_product_match, ai_related_opportunity,
                ai_external_sourcing, ai_demand_evidence, ai_contactability,
                ai_commercial_fit, ai_lead_tier, ai_confidence,
                ai_priority_score, ai_closed_customer_similarity,
                ai_similar_customer_archetype, ai_similarity_reasons,
                ai_channel_role, ai_recommended_outreach_angle,
                ai_primary_reason, ai_information_gaps, ai_evidence,
                contact_name, contact_email, contact_phone, contact_whatsapp,
                linkedin_url, company_website,
                company_address, company_latitude, company_longitude,
                ai_outreach_email_subject,
                ai_outreach_email_body,
                crm_relationship, sync_status, created_at, updated_at
            ) VALUES (
                %s, %s, %s, %s, NULL, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s, %s, %s, %s,
                'pending', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
            )
            RETURNING id, screening_id
            """,
            (
                screening_id, candidate_code(candidate),
                candidate["customer_name"], candidate["source"], candidate["id"],
                datetime.now(timezone.utc), PROMPT_VERSION, MODEL_NAME,
                result.get("ai_customer_type"), result.get("ai_qualification"),
                result.get("ai_exact_product_match") or [],
                result.get("ai_related_opportunity") or [],
                result.get("ai_external_sourcing"), result.get("ai_demand_evidence"),
                result.get("ai_contactability"), result.get("ai_commercial_fit"),
                result.get("ai_lead_tier"), result.get("ai_confidence"),
                result.get("ai_priority_score"),
                result.get("ai_closed_customer_similarity"),
                result.get("ai_similar_customer_archetype"),
                result.get("ai_similarity_reasons"), result.get("ai_channel_role"),
                result.get("ai_recommended_outreach_angle"),
                result.get("ai_primary_reason"), result.get("ai_information_gaps"),
                evidence, result.get("contact_name"), result.get("contact_email"),
                result.get("contact_phone"), result.get("contact_whatsapp"),
                result.get("linkedin_url"), result.get("company_website"),
                result.get("company_address"),
                result.get("company_latitude"),
                result.get("company_longitude"),
                result.get("ai_outreach_email_subject"),
                result.get("ai_outreach_email_body"),
                result.get("crm_relationship"),
            ),
        )
        row = cursor.fetchone()
        cursor.execute(
            """
            UPDATE customer_candidates
            SET qualification_status = 'screened',
                qualification_score = %s,
                qualification_reason = %s,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (
                result.get("ai_priority_score"),
                result.get("ai_primary_reason"),
                candidate["id"],
            ),
        )
    conn.commit()
    return row


def main():
    parser = argparse.ArgumentParser(description="Screen customer_candidates with the existing AI runner")
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--ids", help="Comma-separated customer_candidate IDs")
    selection.add_argument("--top", type=int, help="Screen the next N unscreened candidates")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--no-sync", action="store_true")
    args = parser.parse_args()

    if not 1 <= args.workers <= 8:
        parser.error("--workers must be between 1 and 8")
    if args.top is not None and args.top <= 0:
        parser.error("--top must be greater than zero")

    ids = None
    if args.ids:
        ids = [int(value.strip()) for value in args.ids.split(",") if value.strip()]

    client = get_client()
    with get_connection() as conn:
        candidates = fetch_candidates(conn, ids=ids, limit=args.top)
        print(f"Screening {len(candidates)} customer candidates...")
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = [executor.submit(screen_candidate, client, item) for item in candidates]
            for candidate, future in zip(candidates, futures):
                try:
                    result = future.result()
                    row = save_result(conn, candidate, result)
                    print(
                        f"{row[1]} | {candidate['customer_name']} | "
                        f"Tier={result.get('ai_lead_tier')} | "
                        f"Score={result.get('ai_priority_score')}"
                    )
                except Exception as exc:
                    conn.rollback()
                    print(f"FAILED {candidate['customer_name']}: {type(exc).__name__}: {exc}")

        if not args.no_sync:
            if not WECOM_WEBHOOK_URL:
                raise RuntimeError("WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL is not configured")
            sync_candidate_screening_results(conn, WECOM_WEBHOOK_URL)


if __name__ == "__main__":
    main()
