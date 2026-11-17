"""Scoring configuration shared by every lead-scoring entry point.

This module is intentionally dependency-free: no database, no network, no
environment requirement at import time. Any agent session can import it to
compute the same score from the same dimension inputs.

Change control:
- Bump ``RULE_VERSION`` whenever a weight, threshold or veto rule changes.
- Bump ``PROMPT_VERSION`` when the prompt text changes.
Both are written to ``lead_screening_results`` so historical scores stay
reproducible after the rules move.
"""

from __future__ import annotations

import os

# Prompt text version. Deliberately not environment-overridable: only the V4
# prompt text ships with this code, so an env override could only mislabel the
# rows it writes. Rolling back the prompt means reverting the commit.
PROMPT_VERSION = "V4"

# Rule version. Deliberately *not* environment-derived: the numbers that
# produced a stored score must always be identifiable from the code that
# wrote them, not from whoever's .env was active.
RULE_VERSION = "lead-scoring-rule-v1"

# ---------------------------------------------------------------------------
# Dimensions: (key, max points, English label used in the prompt)
# The maxima sum to 100 so the total is already a 0-100 priority score.
# ---------------------------------------------------------------------------

DIMENSIONS = (
    ("demand_evidence", 25, "Explicit purchasing or demand evidence"),
    ("product_fit", 20, "Product and application fit"),
    ("closed_customer_similarity", 15, "Similarity to closed-customer archetypes"),
    ("high_value_similarity", 10, "High-value customer similarity"),
    ("expected_value", 10, "Expected commercial value"),
    ("repeat_channel", 10, "Repeat-purchase or channel potential"),
    ("contactability", 10, "Contactability"),
)

DIMENSION_KEYS = tuple(key for key, _, _ in DIMENSIONS)
DIMENSION_MAX = {key: maximum for key, maximum, _ in DIMENSIONS}
DIMENSION_LABEL = {key: label for key, _, label in DIMENSIONS}
MAX_TOTAL = sum(DIMENSION_MAX.values())  # 100

# ---------------------------------------------------------------------------
# Tier thresholds (total score >= threshold). Ordered high to low.
# Calibration note: these are the v1 defaults, NOT yet calibrated against a
# historical closed/lost baseline. Treat them as a configurable business
# decision, not a measured constant.
# ---------------------------------------------------------------------------

TIER_THRESHOLDS = (
    ("S", 85),
    ("A", 70),
    ("B", 50),
    ("C", 30),
)
EXCLUDE_TIER = "Exclude"

TIER_ORDER = {EXCLUDE_TIER: 0, "C": 1, "B": 2, "A": 3, "S": 4}
TIER_RANK = {rank: tier for tier, rank in TIER_ORDER.items()}

# ---------------------------------------------------------------------------
# Value potential is derived from the model's value *bands*, not from a
# model-supplied number. Maxima sum to 100.
# ---------------------------------------------------------------------------

VALUE_POINTS = {
    "ai_expected_value_band": {"High": 40, "Medium": 25, "Developing": 12, "Unknown": 0},
    "ai_high_value_customer_similarity": {"High": 20, "Medium": 10, "Low": 4, "Unknown": 0},
    "ai_repeat_purchase_potential": {"High": 20, "Medium": 10, "Low": 4, "Unknown": 0},
    "ai_channel_value_potential": {"High": 10, "Medium": 5, "Low": 2, "Unknown": 0},
    "ai_end_customer_value_potential": {"High": 10, "Medium": 4, "Low": 2, "Unknown": 0},
}

# Enum whitelists shared by prompt, engine and validators.
VALID_EXTERNAL_SOURCING = {"Strong", "Medium", "Weak", "Unclear"}
VALID_COMMERCIAL_FIT = {"Strong", "Medium", "Weak", "Unclear"}
VALID_CONFIDENCE = {"High", "Medium", "Low"}
VALID_LEAD_TIERS = {"S", "A", "B", "C", EXCLUDE_TIER}
VALID_CONTACTABILITY = {"Strong", "Medium", "Weak", "None"}

VALID_CLOSED_SIMILARITY = {"High", "Medium", "Low"}
VALID_VALUE_BAND = {"High", "Medium", "Low", "Unknown"}
VALID_EXPECTED_BAND = {"High", "Medium", "Developing", "Unknown"}
VALID_ARCHETYPE = {
    "RUO Lab", "CDMO", "Distributor", "Cosmetic", "Biotech",
    "Compounding", "Pharma", "Other", "Unknown",
}
VALID_CHANNEL_ROLE = {"End User", "Distributor", "CDMO", "Mixed", "Unknown"}
VALID_YES_NO_UNKNOWN = {"Yes", "No", "Unknown"}

# Screening status written to ai_screening_status.
STATUS_SCORED = "scored"
STATUS_NEEDS_REVIEW = "needs_review"
STATUS_FAILED = "failed"

# Outreach email drafts are only produced for these tiers.
OUTREACH_TIERS = {"S", "A", "B"}


def model_name() -> str:
    """Return the configured screening model id (empty string when unset)."""
    return os.getenv("LEAD_SCREENING_MODEL", "")


def prompt_version() -> str:
    return PROMPT_VERSION
