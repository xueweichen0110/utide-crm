"""Pure scoring rules: dimension normalisation, total, tier and vetoes.

Everything here is deterministic and side-effect free. Given the same model
judgement this module always returns the same total and tier, which is the
whole point: the model supplies auditable sub-judgements, the code owns the
decision boundary.

No database, no network, no config files.
"""

from __future__ import annotations

from .config import (
    DIMENSION_KEYS,
    DIMENSION_MAX,
    EXCLUDE_TIER,
    MAX_TOTAL,
    OUTREACH_TIERS,
    STATUS_NEEDS_REVIEW,
    STATUS_SCORED,
    TIER_ORDER,
    TIER_RANK,
    TIER_THRESHOLDS,
    VALUE_POINTS,
)

# Reasons are stored as stable codes so they can be counted later.
REASON_COMPETITOR_NO_SOURCING = "competitor_no_sourcing"
REASON_WEAK_FIT_WEAK_SOURCING = "weak_fit_weak_sourcing"
REASON_NO_DEMAND_NO_FIT = "no_demand_no_fit"
REASON_LOW_CONFIDENCE_CAP = "low_confidence_cap"
REASON_MISSING_DIMENSIONS_CAP = "missing_dimensions_cap"
REASON_INVALID_FIELDS = "invalid_fields"
REASON_LOW_CONTACTABILITY = "high_score_low_contactability"
REASON_THIN_DEMAND = "thin_demand_evidence"

REASON_LABELS = {
    REASON_COMPETITOR_NO_SOURCING: "竞品或生产商且无外购迹象",
    REASON_WEAK_FIT_WEAK_SOURCING: "商业匹配与外购可能双弱且总分不足 55",
    REASON_NO_DEMAND_NO_FIT: "无需求证据且无产品匹配",
    REASON_LOW_CONFIDENCE_CAP: "模型置信度 Low，层级封顶 C",
    REASON_MISSING_DIMENSIONS_CAP: "维度分缺失，层级封顶 C",
    REASON_INVALID_FIELDS: "存在非法枚举值，已回落默认值",
    REASON_LOW_CONTACTABILITY: "高分但可触达性过低，需人工补联系方式",
    REASON_THIN_DEMAND: "需求证据过于薄弱，需人工复核",
}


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
    except (TypeError, ValueError):
        return minimum
    return max(minimum, min(maximum, value))


def clean_enum(value, allowed, fallback):
    return value if value in allowed else fallback


# ---------------------------------------------------------------------------
# Dimensions
# ---------------------------------------------------------------------------

def normalize_dimensions(raw):
    """Clamp model-supplied dimension scores into their allowed ranges.

    Returns ``(dimensions, missing)``. A missing or non-numeric dimension
    becomes 0 and is reported in ``missing`` so the caller can force review.
    """
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raw = {}

    dimensions = {}
    missing = []

    for key in DIMENSION_KEYS:
        maximum = DIMENSION_MAX[key]
        value = raw.get(key)
        if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
            dimensions[key] = 0
            missing.append(key)
            continue
        dimensions[key] = int(round(clamp(value, 0, maximum)))

    return dimensions, missing


def compute_total(dimensions):
    """Sum dimension scores; the maxima already add up to 100."""
    return int(sum(int(dimensions.get(key, 0)) for key in DIMENSION_KEYS))


def derive_value_score(judgement):
    """Derive the 0-100 value potential score from the model's value bands.

    Returns ``(score, breakdown)``. Unknown or invalid bands score 0 so an
    unverified value never inflates the published figure.
    """
    breakdown = {}
    total = 0

    for field, points in VALUE_POINTS.items():
        band = judgement.get(field)
        score = points.get(band, 0)
        breakdown[field] = {"band": band, "points": score}
        total += score

    return int(total), breakdown


# ---------------------------------------------------------------------------
# Tier
# ---------------------------------------------------------------------------

def base_tier(total):
    for tier, threshold in TIER_THRESHOLDS:
        if total >= threshold:
            return tier
    return EXCLUDE_TIER


def cap_tier(tier, maximum):
    """Lower ``tier`` to at most ``maximum``. Never raises a tier."""
    if TIER_ORDER[tier] <= TIER_ORDER[maximum]:
        return tier
    return maximum


def decide_grade(
    total,
    dimensions,
    *,
    confidence,
    commercial_fit,
    external_sourcing,
    competitor,
    missing_dimensions=(),
    invalid_fields=False,
):
    """Turn a total plus judgement quality signals into tier + status.

    Order matters and is part of the contract:
    1. base tier from the total;
    2. vetoes (turn the lead into Exclude);
    3. caps (can only lower a tier, never raise it);
    4. review flags (affect status only, never the tier).
    """
    tier = base_tier(total)
    reasons = []
    vetoed = False
    capped = False

    # --- 2. vetoes -------------------------------------------------------
    if competitor == "Yes" and external_sourcing == "Weak":
        tier = EXCLUDE_TIER
        vetoed = True
        reasons.append(REASON_COMPETITOR_NO_SOURCING)
    elif commercial_fit == "Weak" and external_sourcing == "Weak" and total < 55:
        tier = EXCLUDE_TIER
        vetoed = True
        reasons.append(REASON_WEAK_FIT_WEAK_SOURCING)
    elif dimensions.get("demand_evidence", 0) == 0 and dimensions.get("product_fit", 0) == 0:
        tier = EXCLUDE_TIER
        vetoed = True
        reasons.append(REASON_NO_DEMAND_NO_FIT)

    # --- 3. caps ---------------------------------------------------------
    if not vetoed:
        if confidence == "Low":
            new_tier = cap_tier(tier, "C")
            if new_tier != tier:
                capped = True
                tier = new_tier
            reasons.append(REASON_LOW_CONFIDENCE_CAP)

        if missing_dimensions:
            new_tier = cap_tier(tier, "C")
            if new_tier != tier:
                capped = True
                tier = new_tier
            reasons.append(REASON_MISSING_DIMENSIONS_CAP)

    # --- 4. review flags -------------------------------------------------
    needs_review = bool(
        vetoed
        or capped
        or invalid_fields
        or missing_dimensions
        or confidence == "Low"
        or dimensions.get("demand_evidence", 0) <= 5
    )

    if (
        tier == "S"
        and dimensions.get("contactability", 0) <= 3
    ):
        needs_review = True
        reasons.append(REASON_LOW_CONTACTABILITY)

    if dimensions.get("demand_evidence", 0) <= 5:
        reasons.append(REASON_THIN_DEMAND)

    if invalid_fields:
        reasons.append(REASON_INVALID_FIELDS)

    return {
        "tier": tier,
        "status": STATUS_NEEDS_REVIEW if needs_review else STATUS_SCORED,
        "reasons": sorted(set(reasons)),
        "vetoed": vetoed,
        "capped": capped,
    }


def outreach_allowed(tier):
    return tier in OUTREACH_TIERS


__all__ = [
    "base_tier",
    "cap_tier",
    "clamp",
    "clean_enum",
    "compute_total",
    "decide_grade",
    "derive_value_score",
    "normalize_dimensions",
    "outreach_allowed",
    "shorten",
    "REASON_LABELS",
    "MAX_TOTAL",
]
