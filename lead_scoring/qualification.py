"""Decide whether a company is a target customer at all.

This is deliberately separate from the 0-100 score. The score answers
"how good is this lead"; this module answers "is it our kind of customer".
Mixing the two is what made 83% of a thin-evidence batch collapse into C: a
company that cannot buy from Utide and a company whose evidence is merely thin
both ended up in the same bucket.

Three verdicts:

``target``
    Nothing rules it out. The score then decides priority.
``needs_verification``
    Could be a target, but a precondition is unproven. Give it a provisional
    score, do not assign a formal grade yet.
``not_target``
    A hard disqualifier is present. No score can override it.

Hard disqualifiers use structured fields, plus one narrow text rule: a sentence
that both names an out-of-scope requirement (GMP, sterile, injectable, ...) and
carries requirement wording ("require", "must", "需要", "必须") disqualifies the
company. Scope wording without that cue only raises a verification flag, because
describing a non-GMP supplier is not the same as demanding GMP material.
"""

from __future__ import annotations

import re

from .config import (
    DIMENSION_KEYS,
    STATUS_NEEDS_REVIEW,
)

TARGET = "target"
NEEDS_VERIFICATION = "needs_verification"
NOT_TARGET = "not_target"

# Reasons a company cannot be a Utide customer.
REASON_COMPETITOR = "competitor_or_inhouse_manufacturer"
REASON_NO_SOURCING = "no_external_sourcing"
REASON_NO_FIT_NO_DEMAND = "no_product_fit_and_no_demand"
REASON_RESEARCH_ONLY_NO_SCOPE = "outside_deliverable_scope"

# Reasons the verdict is not decidable yet.
REASON_LOW_CONFIDENCE = "low_confidence_evidence"
REASON_THIN_DEMAND = "thin_demand_evidence"
REASON_SOURCING_UNCLEAR = "external_sourcing_unclear"
REASON_MISSING_DIMENSIONS = "missing_dimension_scores"
REASON_SCOPE_NEEDS_CHECK = "scope_needs_human_check"

REASON_LABELS = {
    REASON_COMPETITOR: "竞品或自产厂家，不会外购",
    REASON_NO_SOURCING: "商业匹配与外购可能双弱",
    REASON_NO_FIT_NO_DEMAND: "既无产品匹配也无需求证据",
    REASON_RESEARCH_ONLY_NO_SCOPE: "明确要求 GMP/无菌/注射级/注册批准，超出可交付范围",
    REASON_LOW_CONFIDENCE: "模型置信度 Low，证据不足以定性",
    REASON_THIN_DEMAND: "需求证据过于薄弱",
    REASON_SOURCING_UNCLEAR: "外购可能性未判断",
    REASON_MISSING_DIMENSIONS: "维度分缺失，无法判断",
    REASON_SCOPE_NEEDS_CHECK: "证据提到 GMP/注射级等字样但未明确要求，需人工确认",
}

NEXT_ACTIONS = {
    TARGET: "进入优先级排序，按绝对分与相对分档安排触达顺序",
    NEEDS_VERIFICATION: "先补证据：买方主体与用途、目标分子与规格、采购路径，再复评",
    NOT_TARGET: "不分配销售，记录原因用于后续规则校准",
}

# Out-of-scope requirements: Utide is RUO / non-GMP and cannot supply these.
SCOPE_TERMS = (
    "gmp",
    "sterile",
    "injectable",
    "injection grade",
    "usp",
    "anda",
    "nda approval",
    "fda approved",
    "api grade",
)

# A scope term only disqualifies when the sentence also asks for it. "We are
# not a GMP supplier" must not kill the lead; "we require GMP material" must.
REQUIREMENT_CUES = (
    "require",
    "required",
    "requires",
    "requiring",
    "need",
    "needs",
    "must",
    "only accept",
    "only accepts",
    "have to be",
    "要求",
    "需要",
    "必须",
    "只得",
    "需提供",
)


def _text(judgement, *fields):
    parts = []
    for field in fields:
        value = judgement.get(field)
        if isinstance(value, str) and value.strip():
            parts.append(value.lower())
    return " ".join(parts)


def _scope_demand(judgement):
    """Return ``(demands_out_of_scope, mentions_scope)`` from the free text."""
    text = _text(judgement, "ai_qualification", "ai_demand_evidence")
    mentions = False

    for sentence in re.split(r"[.;!?；。\n]+", text):
        if not any(term in sentence for term in SCOPE_TERMS):
            continue
        mentions = True
        if any(cue in sentence for cue in REQUIREMENT_CUES):
            return True, True

    return False, mentions


def judge_target_fit(judgement):
    """Return ``{target_fit, reasons, next_action, labels}`` for one company.

    Pure and deterministic: same judgement in, same verdict out.
    """
    if not isinstance(judgement, dict):
        raise ValueError("judgement must be a dict")

    dimensions = judgement.get("dimension_scores") or {}
    demand = dimensions.get("demand_evidence", 0) or 0
    product_fit = dimensions.get("product_fit", 0) or 0

    competitor = judgement.get("is_competitor_or_manufacturer")
    sourcing = judgement.get("ai_external_sourcing")
    commercial_fit = judgement.get("ai_commercial_fit")
    confidence = judgement.get("ai_confidence")
    missing = [key for key in DIMENSION_KEYS if key not in dimensions]

    reasons = []

    # --- hard disqualifiers (structured fields only) ---------------------
    if competitor == "Yes":
        reasons.append(REASON_COMPETITOR)
    elif commercial_fit == "Weak" and sourcing == "Weak":
        reasons.append(REASON_NO_SOURCING)
    elif demand == 0 and product_fit == 0:
        reasons.append(REASON_NO_FIT_NO_DEMAND)

    # A sentence that demands GMP/sterile/approved material is out of scope:
    # Utide is RUO and non-GMP, so no score can make this deliverable.
    demands_scope, mentions_scope = _scope_demand(judgement)
    if demands_scope:
        reasons.append(REASON_RESEARCH_ONLY_NO_SCOPE)

    if reasons:
        return _verdict(NOT_TARGET, reasons)

    # --- undecided -------------------------------------------------------
    if missing:
        reasons.append(REASON_MISSING_DIMENSIONS)
    if confidence == "Low":
        reasons.append(REASON_LOW_CONFIDENCE)
    if demand <= 5:
        reasons.append(REASON_THIN_DEMAND)
    if sourcing == "Unclear":
        reasons.append(REASON_SOURCING_UNCLEAR)

    # Scope mentioned but not demanded: a human should confirm the request.
    if mentions_scope:
        reasons.append(REASON_SCOPE_NEEDS_CHECK)

    if reasons:
        return _verdict(NEEDS_VERIFICATION, reasons)

    return _verdict(TARGET, [])


def _verdict(target_fit, reasons):
    return {
        "target_fit": target_fit,
        "reasons": sorted(set(reasons)),
        "reason_labels": [REASON_LABELS[reason] for reason in sorted(set(reasons))],
        "next_action": NEXT_ACTIONS[target_fit],
        "recommended_status": (
            STATUS_NEEDS_REVIEW if target_fit != TARGET else "scored"
        ),
    }


__all__ = [
    "NEEDS_VERIFICATION",
    "NOT_TARGET",
    "REASON_LABELS",
    "REQUIREMENT_CUES",
    "SCOPE_TERMS",
    "TARGET",
    "judge_target_fit",
]
