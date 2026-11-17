"""Model call + deterministic finalisation for lead scoring.

Two entry points matter:

``grade_judgement(raw)``
    Pure. Takes an already-collected model judgement and returns the full
    scoring record. No network, no database. This is the function another
    agent session should reuse when it already has a judgement.

``score_evidence(evidence, ...)``
    Calls the model with the V4 prompt (temperature 0), then grades it.
"""

from __future__ import annotations

import json
import os
import re

from .config import (
    DIMENSION_KEYS,
    OUTREACH_TIERS,
    RULE_VERSION,
    VALID_ARCHETYPE,
    VALID_CHANNEL_ROLE,
    VALID_CLOSED_SIMILARITY,
    VALID_COMMERCIAL_FIT,
    VALID_CONFIDENCE,
    VALID_CONTACTABILITY,
    VALID_EXPECTED_BAND,
    VALID_EXTERNAL_SOURCING,
    VALID_LEAD_TIERS,
    VALID_VALUE_BAND,
    VALID_YES_NO_UNKNOWN,
    model_name,
    prompt_version,
)
from .prompt import SYSTEM_PROMPT, build_generic_prompt, build_signal_prompt
from .products import clean_product_fields
from .rubric import (
    clean_enum,
    compute_total,
    decide_grade,
    derive_value_score,
    normalize_dimensions,
    shorten,
)

DEFAULT_TEMPERATURE = 0.0


# ---------------------------------------------------------------------------
# Client / transport
# ---------------------------------------------------------------------------

def get_client():
    """Select provider credentials using LEAD_SCREENING_MODEL."""
    from openai import OpenAI  # imported lazily so rule-only use needs no SDK

    name = model_name().strip().lower()
    if not name:
        raise RuntimeError("LEAD_SCREENING_MODEL is not configured.")
    provider = "DEEPSEEK" if name.startswith("deepseek") else "KIMI"
    api_key = os.getenv(f"{provider}_API_KEY")
    if not api_key:
        raise RuntimeError(f"{provider}_API_KEY is not configured.")

    base_url = os.getenv(f"{provider}_BASE_URL")
    if not base_url:
        raise RuntimeError(f"{provider}_BASE_URL is not configured.")
    return OpenAI(api_key=api_key, base_url=base_url)


def parse_json_response(content):
    content = (content or "").strip()

    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*", "", content)
        content = re.sub(r"\s*```$", "", content)

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", content, re.S)
        if not match:
            raise
        return json.loads(match.group(0))


def judge(
    user_prompt,
    *,
    client=None,
    system_prompt=SYSTEM_PROMPT,
    model=None,
    temperature=DEFAULT_TEMPERATURE,
    on_response=None,
):
    """Ask the model for a V4 judgement and return the parsed JSON object."""
    client = client or get_client()
    model = model or model_name()
    if not model:
        raise RuntimeError("LEAD_SCREENING_MODEL is not configured.")

    response = client.chat.completions.create(
        model=model,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )
    if on_response is not None:
        on_response(response)

    text = response.choices[0].message.content
    return parse_json_response(text)


# ---------------------------------------------------------------------------
# Finalisation (pure)
# ---------------------------------------------------------------------------

def _enum_with_warning(raw, field, allowed, fallback, warnings):
    value = raw.get(field)
    if value in allowed:
        return value
    if value is not None:
        warnings.append(f"{field}={value!r}")
    else:
        warnings.append(f"{field}=missing")
    return fallback


def grade_judgement(raw, *, detected_product=None, product_cleaning=True):
    """Convert a V4 model judgement into the stored scoring record.

    Deterministic: identical input yields an identical total, tier and status.
    Raises ValueError when no dimension score is usable at all — that means the
    call itself is broken and must not silently become an Exclude.
    """
    if not isinstance(raw, dict):
        raise ValueError("model judgement must be a JSON object")

    raw = dict(raw)
    if product_cleaning:
        raw = clean_product_fields(raw, detected_product)

    warnings = []

    dimensions, missing = normalize_dimensions(raw.get("dimension_scores"))
    if len(missing) == len(DIMENSION_KEYS):
        raise ValueError("model returned no usable dimension_scores")

    total = compute_total(dimensions)

    confidence = _enum_with_warning(raw, "ai_confidence", VALID_CONFIDENCE, "Low", warnings)
    commercial_fit = _enum_with_warning(
        raw, "ai_commercial_fit", VALID_COMMERCIAL_FIT, "Unclear", warnings
    )
    external_sourcing = _enum_with_warning(
        raw, "ai_external_sourcing", VALID_EXTERNAL_SOURCING, "Unclear", warnings
    )
    competitor = _enum_with_warning(
        raw, "is_competitor_or_manufacturer", VALID_YES_NO_UNKNOWN, "Unknown", warnings
    )
    contactability = _enum_with_warning(
        raw, "ai_contactability", VALID_CONTACTABILITY, "None", warnings
    )
    closed_similarity = _enum_with_warning(
        raw, "ai_closed_customer_similarity", VALID_CLOSED_SIMILARITY, "Low", warnings
    )
    high_value_similarity = _enum_with_warning(
        raw, "ai_high_value_customer_similarity", VALID_VALUE_BAND, "Unknown", warnings
    )
    expected_band = _enum_with_warning(
        raw, "ai_expected_value_band", VALID_EXPECTED_BAND, "Unknown", warnings
    )
    repeat_potential = _enum_with_warning(
        raw, "ai_repeat_purchase_potential", VALID_VALUE_BAND, "Unknown", warnings
    )
    channel_value = _enum_with_warning(
        raw, "ai_channel_value_potential", VALID_VALUE_BAND, "Unknown", warnings
    )
    end_customer_value = _enum_with_warning(
        raw, "ai_end_customer_value_potential", VALID_VALUE_BAND, "Unknown", warnings
    )
    attribution = _enum_with_warning(
        raw, "ai_attribution_confidence", VALID_CONFIDENCE, "Low", warnings
    )
    archetype = _enum_with_warning(
        raw, "ai_similar_customer_archetype", VALID_ARCHETYPE, "Unknown", warnings
    )
    channel_role = _enum_with_warning(
        raw, "ai_channel_role", VALID_CHANNEL_ROLE, "Unknown", warnings
    )

    suggested_tier = raw.get("ai_suggested_tier")
    if suggested_tier not in VALID_LEAD_TIERS:
        suggested_tier = None

    value_score, value_breakdown = derive_value_score({
        "ai_expected_value_band": expected_band,
        "ai_high_value_customer_similarity": high_value_similarity,
        "ai_repeat_purchase_potential": repeat_potential,
        "ai_channel_value_potential": channel_value,
        "ai_end_customer_value_potential": end_customer_value,
    })

    grade = decide_grade(
        total,
        dimensions,
        confidence=confidence,
        commercial_fit=commercial_fit,
        external_sourcing=external_sourcing,
        competitor=competitor,
        missing_dimensions=missing,
        invalid_fields=bool(warnings),
    )
    tier = grade["tier"]

    rationale = raw.get("dimension_rationale")
    if not isinstance(rationale, dict):
        rationale = {}
    rationale = {
        key: shorten(rationale.get(key), 240)
        for key in DIMENSION_KEYS
        if rationale.get(key)
    }

    email_subject = raw.get("ai_outreach_email_subject") or ""
    email_body = raw.get("ai_outreach_email_body") or ""
    if tier not in OUTREACH_TIERS:
        # Tier is decided here, so an out-of-tier draft must be dropped here.
        email_subject = ""
        email_body = ""

    return {
        # commercial judgement
        "ai_customer_type": shorten(raw.get("ai_customer_type"), 500),
        "ai_qualification": shorten(raw.get("ai_qualification"), 1000),
        "ai_exact_product_match": ", ".join(
            str(item) for item in raw.get("ai_exact_product_match") or [] if item
        ),
        "ai_related_opportunity": ", ".join(
            str(item) for item in raw.get("ai_related_opportunity") or [] if item
        ),
        "ai_external_sourcing": external_sourcing,
        "ai_demand_evidence": shorten(raw.get("ai_demand_evidence"), 2000),
        "ai_contactability": contactability,
        "ai_commercial_fit": commercial_fit,
        "ai_confidence": confidence,
        "is_competitor_or_manufacturer": competitor,
        "ai_primary_reason": shorten(raw.get("ai_primary_reason"), 2000),
        "ai_information_gaps": shorten(raw.get("ai_information_gaps"), 2000),
        "ai_evidence": shorten(raw.get("ai_evidence"), 3000),

        # value potential (derived, not model-supplied)
        "ai_closed_customer_similarity": closed_similarity,
        "ai_high_value_customer_similarity": high_value_similarity,
        "ai_expected_value_band": expected_band,
        "ai_repeat_purchase_potential": repeat_potential,
        "ai_channel_value_potential": channel_value,
        "ai_end_customer_value_potential": end_customer_value,
        "ai_value_potential_score": value_score,
        "ai_value_reasons": shorten(raw.get("ai_value_reasons"), 2000),
        "ai_attribution_confidence": attribution,
        "ai_similar_customer_archetype": archetype,
        "ai_similarity_reasons": shorten(raw.get("ai_similarity_reasons"), 2000),
        "ai_channel_role": channel_role,
        "ai_recommended_outreach_angle": shorten(
            raw.get("ai_recommended_outreach_angle"), 2000
        ),

        # scoring (decided by code)
        "dimension_scores": dimensions,
        "dimension_rationale": rationale,
        "ai_priority_score": total,
        "ai_lead_tier": tier,
        "ai_suggested_tier": suggested_tier,
        "ai_screening_status": grade["status"],
        "grade_reasons": grade["reasons"],
        "missing_dimensions": missing,
        "validation_warnings": warnings,
        "value_score_breakdown": value_breakdown,

        # provenance
        "scoring_rule_version": RULE_VERSION,
        "prompt_version": prompt_version(),

        # contacts / drafts
        "contact_name": raw.get("contact_name") or "",
        "contact_email": raw.get("contact_email") or "",
        "contact_phone": raw.get("contact_phone") or "",
        "contact_whatsapp": raw.get("contact_whatsapp") or "",
        "linkedin_url": raw.get("linkedin_url") or "",
        "company_website": raw.get("company_website") or "",
        "company_address": raw.get("company_address") or "",
        "ai_outreach_email_subject": email_subject,
        "ai_outreach_email_body": email_body,
        "crm_relationship": raw.get("crm_relationship") or "Unknown",
    }


def score_evidence(
    evidence,
    *,
    client=None,
    model=None,
    temperature=DEFAULT_TEMPERATURE,
    detected_product=None,
    prompt_builder=None,
    system_prompt=SYSTEM_PROMPT,
):
    """Judge arbitrary evidence with the model, then grade it."""
    if prompt_builder is None:
        # A market-intelligence signal has this exact shape; anything else goes
        # through the generic JSON payload prompt.
        prompt_builder = (
            build_signal_prompt
            if isinstance(evidence, dict) and "market_intelligence_code" in evidence
            else build_generic_prompt
        )

    raw = judge(
        prompt_builder(evidence),
        client=client,
        model=model,
        temperature=temperature,
        system_prompt=system_prompt,
    )
    return grade_judgement(raw, detected_product=detected_product)


__all__ = [
    "DEFAULT_TEMPERATURE",
    "get_client",
    "grade_judgement",
    "judge",
    "parse_json_response",
    "score_evidence",
]
