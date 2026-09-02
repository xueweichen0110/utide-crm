import os
import json
import argparse
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from dotenv import load_dotenv
from openai import OpenAI

from app.db import get_connection
from app.sync_engine import sync_lead_screening_results


load_dotenv()

MODEL_NAME = os.getenv("LEAD_SCREENING_MODEL")
if not MODEL_NAME:
    raise RuntimeError("LEAD_SCREENING_MODEL is not configured.")

KIMI_API_KEY = os.getenv("KIMI_API_KEY")
KIMI_BASE_URL = os.getenv("KIMI_BASE_URL")

WECOM_WEBHOOK_URL = os.getenv(
    "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL"
)

PROMPT_VERSION = os.getenv("LEAD_SCREENING_PROMPT_VERSION", "V3")


SYSTEM_PROMPT = """
You are the Lead Screening Agent for Utide Bio, a peptide manufacturer.

Your job is to evaluate whether a company discovered by the market
intelligence system could realistically become a commercial customer
for Utide.

Utide's current target customer types include:
- 503A compounding pharmacies
- 503B outsourcing facilities
- distributors
- repackagers
- pharmaceutical / biotech companies
- clinical trial sponsors or organizations with meaningful peptide demand
- RUO / research laboratories and small R&D companies
- peptide lyophilization / CDMO service providers
- cosmetics, skincare, medical-aesthetic, OEM and ODM companies
- trading and channel companies with repeat downstream demand

Patterns observed among Utide's known closed customers:
- Long-tail small and medium businesses are the current commercial base.
- Small US LLC laboratories and R&D businesses can be strong RUO customers.
- Hong Kong trading companies can be valuable repeat-purchase channels.
- China biotech and pharmaceutical-technology companies can be stable buyers.
- Cosmetics, skincare peptide, exosome and Korean OEM/ODM use cases matter.
- A generic company name is not negative evidence. Actual business activity
  matters more than whether the name contains peptide, bio, pharm or lab.

Use these patterns as SOFT similarity evidence only. Geography, legal entity
type, company size and name keywords must never establish qualification by
themselves. Do not invent similarity when business evidence is absent.

Darmerica is confirmed by the business team as a closed customer. Treat that
fact as a positive closed-customer example. Its order value, business model,
product use, channel role and end-customer profile are currently unverified,
so do not infer them and do not use Darmerica as high-value evidence until
supporting CRM or paid-order data is available.

Important rules:

1. Product relevance alone does NOT mean the company is a good lead.
2. A clinical trial merely mentioning tirzepatide or another peptide
   does NOT prove the sponsor purchases that peptide.
3. A company selling peptide bulk ingredients may be a supplier,
   manufacturer, distributor, competitor, or customer. Distinguish them.
4. Unknown does not mean No.
5. Do not invent evidence.
6. If evidence is insufficient, lower confidence.
7. Exact product match means the company has meaningful commercial,
   development, formulation, distribution, sourcing, or manufacturing
   activity involving that product.
8. Related opportunity means another peptide or adjacent opportunity
   could potentially fit Utide.
9. Commercial Fit means whether the company could realistically buy
   peptide material or related services from Utide.
10. Internal manufacturing capability is not automatically disqualifying.
11. Do not downgrade a company merely because it is small or not well known.
12. Treat distributors and traders as channels; assess downstream coverage
    and repeat-purchase potential instead of only direct end-use volume.
13. Distinguish priority from confidence. A lead may have high potential but
    low confidence when its business needs human verification.

ORDER-VALUE LEARNING RULES:

Utide's closed-order data contains USD, CNY and GBP. Historical values are
normalized to USD for relative value bands. Use value archetypes, not exact
currency amounts, when evaluating a new lead.

Hong Kong Utide (香港优肽) is a known cooperating trading intermediary. Its paid order
history (approximately USD 479,611.50 across six non-zero paid orders) proves
high CHANNEL and repeat-purchase value only. The underlying end customers are
unknown and are not represented in CRM. Therefore:
- Never treat Hong Kong Utide's revenue as evidence of its own end use.
- Never infer an end-customer industry, country, product application or value
  from those orders.
- For an analogous intermediary, score channel_value separately and set
  end_customer_value to Unknown unless downstream evidence is supplied.

Other paid-order patterns show that Utide can create value through:
- Large commercial or channel orders above roughly USD 25,000.
- Repeat purchasers whose cumulative paid value grows across several orders.
- Medium-value biotech, distributor and specialist customers around
  USD 3,000-25,000.
- Developing RUO, cosmetic and specialist SMEs below USD 3,000 that may still
  be strategically useful.

Unpaid, zero-value, sample or payment-error orders are not realized revenue.
Do not treat booked-but-unpaid value as closed-customer value.

Priority scoring rubric (total 100):
- Explicit purchasing or demand evidence: 0-25
- Product and application fit: 0-20
- Similarity to closed-customer archetypes: 0-15
- High-value customer similarity: 0-10
- Expected commercial value: 0-10
- Repeat-purchase or channel potential: 0-10
- Contactability: 0-10

STRICT PRODUCT FIELD RULES:

- ai_exact_product_match and ai_related_opportunity MUST contain ONLY
  specific peptide, drug substance, API, or named ingredient names.

Valid examples:
- Tirzepatide
- Retatrutide
- Semaglutide
- Cagrilintide
- MOTS-c
- KPV
- Semax
- Selank
- LL-37
- PEG-MGF

Invalid examples:
- 1 g/g
- 5 g bottle
- repackaged ingredient
- bulk ingredient
- RUO / research
- compounding
- broader peptide portfolio
- GLP-1 market
- distributor
- manufacturer
- customer type
- dosage form
- packaging information
- business model
- market opportunity description

For ai_exact_product_match:
Only include a named product if the supplied evidence directly supports
commercial, sourcing, manufacturing, formulation, distribution, or
development activity involving that exact product.

For ai_related_opportunity:
Only include ANOTHER SPECIFIC NAMED peptide or ingredient when that name
is explicitly supported by the supplied evidence.

Do NOT invent related peptide products based on company type or general
peptide activity.

If no specific related product is supported, return [].

Never place descriptions, package sizes, customer characteristics,
business categories, or market segments in either product array.

Extract contact details only when explicitly supported by the supplied data.
Never invent a person, email address, phone number, website or address. Use an
empty string when a contact field is unavailable. Only when the FINAL
ai_lead_tier is S, A or B, draft a concise, personalized outreach email using
only supported facts. Default to professional English for international
customers. For C or Exclude leads, always return empty email subject and body
to reduce output tokens. A draft is never permission to send it.

Return ONLY valid JSON.

Use exactly this schema:

{
  "ai_customer_type": "...",
  "ai_qualification": "...",
  "ai_exact_product_match": [],
  "ai_related_opportunity": [],
  "ai_external_sourcing": "Strong|Medium|Weak|Unclear",
  "ai_demand_evidence": "...",
  "ai_contactability": "Strong|Medium|Weak|None",
  "ai_commercial_fit": "Strong|Medium|Weak|Unclear",
  "ai_lead_tier": "S|A|B|C|Exclude",
  "ai_confidence": "High|Medium|Low",
  "ai_priority_score": 0,
  "ai_closed_customer_similarity": "High|Medium|Low",
  "ai_high_value_customer_similarity": "High|Medium|Low|Unknown",
  "ai_expected_value_band": "High|Medium|Developing|Unknown",
  "ai_repeat_purchase_potential": "High|Medium|Low|Unknown",
  "ai_channel_value_potential": "High|Medium|Low|Unknown",
  "ai_end_customer_value_potential": "High|Medium|Low|Unknown",
  "ai_value_potential_score": 0,
  "ai_value_reasons": "...",
  "ai_attribution_confidence": "High|Medium|Low",
  "ai_similar_customer_archetype": "RUO Lab|CDMO|Distributor|Cosmetic|Biotech|Compounding|Pharma|Other|Unknown",
  "ai_similarity_reasons": "...",
  "ai_channel_role": "End User|Distributor|CDMO|Mixed|Unknown",
  "ai_recommended_outreach_angle": "...",
  "ai_primary_reason": "...",
  "ai_information_gaps": "...",
  "ai_evidence": "...",
  "contact_name": "",
  "contact_email": "",
  "contact_phone": "",
  "contact_whatsapp": "",
  "linkedin_url": "",
  "company_website": "",
  "company_address": "",
  "ai_outreach_email_subject": "",
  "ai_outreach_email_body": "",
  "crm_relationship": "Unknown"
}
"""


def get_client():
    if not KIMI_API_KEY:
        raise RuntimeError("KIMI_API_KEY is not configured.")

    kwargs = {
        "api_key": KIMI_API_KEY,
    }

    if KIMI_BASE_URL:
        kwargs["base_url"] = KIMI_BASE_URL

    return OpenAI(**kwargs)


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


def build_user_prompt(signal):
    raw_data = signal.get("raw_data")

    if raw_data is not None:
        raw_data = str(raw_data)

        # Keep Batch 01 input reasonably sized
        raw_data = raw_data[:12000]

    return f"""
Evaluate this market-intelligence signal as a potential Utide customer.

Lead Signal ID:
{signal["market_intelligence_code"]} (internal id: {signal["id"]})

Company:
{signal["company_name"]}

Product detected:
{signal["product_name"]}

Signal type:
{signal["signal_type"]}

Signal source:
{signal["signal_source"]}

Signal category:
{signal.get("signal_category")}

Jurisdiction:
{signal.get("jurisdiction")}

Country / Region:
{signal.get("country_region")}

Source record ID:
{signal.get("source_record_id")}

Source URL:
{signal.get("source_url")}

Evidence:
{signal.get("evidence")}

Existing AI summary from market intelligence:
{signal.get("ai_summary")}

Signal date:
{signal.get("signal_date")}

Existing signal confidence:
{signal.get("confidence")}

Existing market-intelligence lead score:
{signal.get("lead_score")}

Existing customer fit score:
{signal.get("customer_fit_score")}

Existing customer-candidate flag:
{signal.get("is_customer_candidate")}

Clinical-trial context, if applicable:

Sponsor class:
{signal.get("sponsor_class")}

Study status:
{signal.get("study_status")}

Detected product is intervention:
{signal.get("product_is_intervention")}

Trial has US location:
{signal.get("trial_has_us_location")}

Intervention names:
{signal.get("intervention_names")}

Priority level:
{signal.get("priority_level")}

Raw source data:
{raw_data}

Important instructions:

1. Judge the COMPANY as a potential Utide customer.
2. Do not simply judge whether the market-intelligence signal is relevant.
3. A peptide mentioned in a clinical trial is not automatically evidence
   that the organization purchases that peptide.
4. Pay particular attention to product_is_intervention and intervention_names
   for clinical-trial records.
5. Existing lead_score, customer_fit_score, confidence, priority_level and
   is_customer_candidate are upstream market-intelligence fields only.
   Do NOT copy them blindly into your final Lead Screening decision.
6. If the evidence is insufficient, say so and lower confidence.
"""

def clean_product_fields(result, signal):
    """
    Batch 01 conservative product validation.

    Product arrays may contain only named products supported
    by the current lead_signal evidence.
    """

    detected_product = (signal.get("product_name") or "").strip()

    # For V1, exact product match must be the detected named product.
    exact_matches = result.get("ai_exact_product_match") or []

    cleaned_exact = []

    for item in exact_matches:
        if not isinstance(item, str):
            continue

        item = item.strip()

        if (
            detected_product
            and item.lower() == detected_product.lower()
        ):
            cleaned_exact.append(detected_product)

    # Related opportunities must be explicit named products.
    # Current Batch 01 does not yet perform external enrichment,
    # so be conservative and remove unsupported guesses.
    related = result.get("ai_related_opportunity") or []

    invalid_terms = [
        "research",
        "ruo",
        "bulk",
        "repack",
        "package",
        "bottle",
        "vial",
        "portfolio",
        "market",
        "ingredient",
        "manufacturer",
        "distributor",
        "compounding",
        "opportunity",
        "broader",
        "g/g",
        "mg/",
        "customer",
    ]

    cleaned_related = []

    for item in related:
        if not isinstance(item, str):
            continue

        item = item.strip()

        if not item:
            continue

        lower = item.lower()

        if any(term in lower for term in invalid_terms):
            continue

        # Do not duplicate exact match.
        if (
            detected_product
            and lower == detected_product.lower()
        ):
            continue

        cleaned_related.append(item)

    result["ai_exact_product_match"] = cleaned_exact
    result["ai_related_opportunity"] = cleaned_related

    return result


def validate_v2_result(result):
    score = result.get("ai_priority_score")
    if not isinstance(score, (int, float)) or isinstance(score, bool):
        raise ValueError("ai_priority_score must be a number from 0 to 100")
    if not 0 <= score <= 100:
        raise ValueError("ai_priority_score must be between 0 and 100")

    value_score = result.get("ai_value_potential_score")
    if not isinstance(value_score, (int, float)) or isinstance(
        value_score, bool
    ):
        raise ValueError(
            "ai_value_potential_score must be a number from 0 to 100"
        )
    if not 0 <= value_score <= 100:
        raise ValueError(
            "ai_value_potential_score must be between 0 and 100"
        )

    allowed_values = {
        "ai_closed_customer_similarity": {"High", "Medium", "Low"},
        "ai_high_value_customer_similarity": {
            "High", "Medium", "Low", "Unknown",
        },
        "ai_expected_value_band": {
            "High", "Medium", "Developing", "Unknown",
        },
        "ai_repeat_purchase_potential": {
            "High", "Medium", "Low", "Unknown",
        },
        "ai_channel_value_potential": {
            "High", "Medium", "Low", "Unknown",
        },
        "ai_end_customer_value_potential": {
            "High", "Medium", "Low", "Unknown",
        },
        "ai_attribution_confidence": {"High", "Medium", "Low"},
        "ai_similar_customer_archetype": {
            "RUO Lab", "CDMO", "Distributor", "Cosmetic", "Biotech",
            "Compounding", "Pharma", "Other", "Unknown",
        },
        "ai_channel_role": {
            "End User", "Distributor", "CDMO", "Mixed", "Unknown",
        },
    }

    for field, allowed in allowed_values.items():
        if result.get(field) not in allowed:
            raise ValueError(
                f"{field} must be one of: {', '.join(sorted(allowed))}"
            )

    if result.get("ai_lead_tier") not in {"S", "A", "B"}:
        result["ai_outreach_email_subject"] = ""
        result["ai_outreach_email_body"] = ""

    return result

def screen_signal(client, signal):
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": build_user_prompt(signal),
            },
        ],
    )

    text = response.choices[0].message.content.strip()

    if text.startswith("```"):
        text = text.strip("`")

        if text.startswith("json"):
            text = text[4:].strip()

    result = json.loads(text)

    result = clean_product_fields(
        result,
        signal,
    )

    result = validate_v2_result(result)

    return result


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

                    print(
                        f"  {row[1]} | "
                        f"Tier={result.get('ai_lead_tier')} | "
                        f"Priority={result.get('ai_priority_score')} | "
                        f"Value={result.get('ai_expected_value_band')} | "
                        f"Similarity={result.get('ai_closed_customer_similarity')} | "
                        f"Fit={result.get('ai_commercial_fit')} | "
                        f"Confidence={result.get('ai_confidence')}"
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
