"""Reusable lead-scoring package.

Designed so a second agent session can reuse the exact same rubric:

    from lead_scoring import grade_judgement, score_evidence

    record = score_evidence({"company_name": "Acme Labs", ...})
    record["ai_lead_tier"]      # S / A / B / C / Exclude  (computed by code)
    record["ai_priority_score"] # 0-100                     (computed by code)

or from the shell:

    python -m lead_scoring --input evidence.json
    python -m lead_scoring --judgement judgement.json

No database or network is touched unless the model is actually called.
"""

from __future__ import annotations

from .config import (
    DIMENSION_KEYS,
    DIMENSION_MAX,
    MAX_TOTAL,
    PROMPT_VERSION,
    RULE_VERSION,
    TIER_THRESHOLDS,
)
from .engine import (
    DEFAULT_TEMPERATURE,
    get_client,
    grade_judgement,
    judge,
    score_evidence,
)
from .prompt import (
    DIRECTORY_PROMPT,
    PERSONA_PROMPT,
    SYSTEM_PROMPT,
    build_generic_prompt,
    build_signal_prompt,
)
from .qualification import (
    NEEDS_VERIFICATION,
    NOT_TARGET,
    TARGET,
    judge_target_fit,
)
from .relative import describe, relative_tiers, relative_tiers_for_rows
from .rubric import (
    base_tier,
    cap_tier,
    compute_total,
    decide_grade,
    derive_value_score,
    normalize_dimensions,
)

__all__ = [
    "DEFAULT_TEMPERATURE",
    "DIMENSION_KEYS",
    "DIMENSION_MAX",
    "DIRECTORY_PROMPT",
    "MAX_TOTAL",
    "NEEDS_VERIFICATION",
    "NOT_TARGET",
    "PERSONA_PROMPT",
    "PROMPT_VERSION",
    "RULE_VERSION",
    "SYSTEM_PROMPT",
    "TARGET",
    "TIER_THRESHOLDS",
    "base_tier",
    "build_generic_prompt",
    "build_signal_prompt",
    "cap_tier",
    "compute_total",
    "decide_grade",
    "derive_value_score",
    "describe",
    "get_client",
    "grade_judgement",
    "judge",
    "judge_target_fit",
    "normalize_dimensions",
    "relative_tiers",
    "relative_tiers_for_rows",
    "score_evidence",
]
