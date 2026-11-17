"""Unit tests for the standalone scoring package.

Run from the repository root::

    python -m unittest discover -s lead_scoring/tests -t .

or from inside the package directory::

    python -m unittest discover -s tests

No database, no network, no environment variables required.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

# Allow running the tests without installing the package.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from lead_scoring import (  # noqa: E402
    MAX_TOTAL,
    compute_total,
    decide_grade,
    derive_value_score,
    grade_judgement,
    normalize_dimensions,
)
from lead_scoring.products import clean_product_fields  # noqa: E402
from lead_scoring.rubric import base_tier, cap_tier  # noqa: E402


def make_judgement(dimensions=None, **overrides):
    payload = {
        "dimension_scores": dimensions
        or {
            "demand_evidence": 20,
            "product_fit": 16,
            "closed_customer_similarity": 12,
            "high_value_similarity": 6,
            "expected_value": 6,
            "repeat_channel": 8,
            "contactability": 8,
        },
        "ai_confidence": "High",
        "ai_contactability": "Strong",
        "ai_commercial_fit": "Strong",
        "ai_external_sourcing": "Medium",
        "is_competitor_or_manufacturer": "No",
        "ai_closed_customer_similarity": "High",
        "ai_expected_value_band": "Medium",
        "ai_high_value_customer_similarity": "Medium",
        "ai_repeat_purchase_potential": "High",
        "ai_channel_value_potential": "Medium",
        "ai_end_customer_value_potential": "Low",
        "ai_attribution_confidence": "High",
        "ai_similar_customer_archetype": "Biotech",
        "ai_channel_role": "End User",
        "ai_suggested_tier": "A",
        "ai_priority_reason": "test",
        "ai_outreach_email_subject": "Hello",
        "ai_outreach_email_body": "Body",
    }
    payload.update(overrides)
    return payload


class DimensionTests(unittest.TestCase):
    def test_maxima_sum_to_100(self):
        self.assertEqual(MAX_TOTAL, 100)

    def test_values_are_clamped_to_their_maximum(self):
        dims, missing = normalize_dimensions(
            {"demand_evidence": 999, "contactability": -3}
        )
        self.assertEqual(dims["demand_evidence"], 25)
        self.assertEqual(dims["contactability"], 0)
        self.assertEqual(
            set(missing),
            {
                "product_fit",
                "closed_customer_similarity",
                "high_value_similarity",
                "expected_value",
                "repeat_channel",
            },
        )

    def test_total_is_the_sum_of_dimensions(self):
        dims, _ = normalize_dimensions(make_judgement()["dimension_scores"])
        self.assertEqual(compute_total(dims), 76)


class TierTests(unittest.TestCase):
    def test_threshold_boundaries(self):
        cases = [
            (100, "S"), (85, "S"), (84, "A"), (70, "A"),
            (69, "B"), (50, "B"), (49, "C"), (30, "C"), (29, "Exclude"),
        ]
        for total, expected in cases:
            with self.subTest(total=total):
                self.assertEqual(base_tier(total), expected)

    def test_cap_only_lowers(self):
        self.assertEqual(cap_tier("A", "C"), "C")
        self.assertEqual(cap_tier("C", "A"), "C")
        self.assertEqual(cap_tier("Exclude", "C"), "Exclude")


class GradeTests(unittest.TestCase):
    def test_clean_lead_is_scored_without_rules(self):
        record = grade_judgement(make_judgement())
        self.assertEqual(record["ai_priority_score"], 76)
        self.assertEqual(record["ai_lead_tier"], "A")
        self.assertEqual(record["ai_screening_status"], "scored")
        self.assertEqual(record["grade_reasons"], [])

    def test_competitor_without_sourcing_is_excluded(self):
        record = grade_judgement(
            make_judgement(
                is_competitor_or_manufacturer="Yes",
                ai_external_sourcing="Weak",
            )
        )
        self.assertEqual(record["ai_lead_tier"], "Exclude")
        self.assertIn("competitor_no_sourcing", record["grade_reasons"])
        self.assertEqual(record["ai_outreach_email_body"], "")

    def test_weak_fit_and_weak_sourcing_below_55_is_excluded(self):
        dims = {
            "demand_evidence": 4,
            "product_fit": 6,
            "closed_customer_similarity": 5,
            "high_value_similarity": 0,
            "expected_value": 0,
            "repeat_channel": 2,
            "contactability": 6,
        }
        record = grade_judgement(
            make_judgement(
                dimensions=dims,
                ai_commercial_fit="Weak",
                ai_external_sourcing="Weak",
                ai_confidence="Medium",
                ai_contactability="Medium",
            )
        )
        self.assertEqual(record["ai_priority_score"], 23)
        self.assertEqual(record["ai_lead_tier"], "Exclude")

    def test_low_confidence_caps_tier_at_c(self):
        record = grade_judgement(make_judgement(ai_confidence="Low"))
        self.assertEqual(record["ai_lead_tier"], "C")
        self.assertEqual(record["ai_screening_status"], "needs_review")
        self.assertIn("low_confidence_cap", record["grade_reasons"])

    def test_missing_dimension_caps_and_flags_review(self):
        dims = dict(make_judgement()["dimension_scores"])
        dims.pop("repeat_channel")
        record = grade_judgement(make_judgement(dimensions=dims))
        self.assertEqual(record["ai_lead_tier"], "C")
        self.assertIn("repeat_channel", record["missing_dimensions"])
        self.assertIn("missing_dimensions_cap", record["grade_reasons"])

    def test_no_usable_dimensions_raises(self):
        with self.assertRaises(ValueError):
            grade_judgement({"ai_confidence": "High"})

    def test_thin_demand_needs_review_but_keeps_tier(self):
        dims = {
            "demand_evidence": 2,
            "product_fit": 20,
            "closed_customer_similarity": 15,
            "high_value_similarity": 10,
            "expected_value": 10,
            "repeat_channel": 10,
            "contactability": 10,
        }
        record = grade_judgement(make_judgement(dimensions=dims))
        self.assertEqual(record["ai_priority_score"], 77)
        self.assertEqual(record["ai_lead_tier"], "A")
        self.assertEqual(record["ai_screening_status"], "needs_review")
        self.assertIn("thin_demand_evidence", record["grade_reasons"])

    def test_email_is_dropped_for_c_tier(self):
        record = grade_judgement(make_judgement(ai_confidence="Low"))
        self.assertEqual(record["ai_lead_tier"], "C")
        self.assertEqual(record["ai_outreach_email_subject"], "")
        self.assertEqual(record["ai_outreach_email_body"], "")

    def test_model_suggested_tier_is_kept_for_audit_only(self):
        record = grade_judgement(make_judgement(ai_suggested_tier="S"))
        self.assertEqual(record["ai_suggested_tier"], "S")
        # The computed tier must not be overwritten by the suggestion.
        self.assertEqual(record["ai_lead_tier"], "A")

    def test_invalid_enum_falls_back_and_flags_review(self):
        record = grade_judgement(make_judgement(ai_commercial_fit="Excellent"))
        self.assertEqual(record["ai_commercial_fit"], "Unclear")
        self.assertEqual(record["ai_screening_status"], "needs_review")
        self.assertIn("invalid_fields", record["grade_reasons"])

    def test_grading_is_deterministic(self):
        first = grade_judgement(make_judgement())
        second = grade_judgement(make_judgement())
        self.assertEqual(first["ai_priority_score"], second["ai_priority_score"])
        self.assertEqual(first["ai_lead_tier"], second["ai_lead_tier"])
        self.assertEqual(first["grade_reasons"], second["grade_reasons"])


class ValueScoreTests(unittest.TestCase):
    def test_value_bands_map_to_points(self):
        score, breakdown = derive_value_score({
            "ai_expected_value_band": "High",
            "ai_high_value_customer_similarity": "High",
            "ai_repeat_purchase_potential": "High",
            "ai_channel_value_potential": "High",
            "ai_end_customer_value_potential": "High",
        })
        self.assertEqual(score, 100)
        self.assertEqual(breakdown["ai_expected_value_band"]["points"], 40)

    def test_unknown_bands_score_zero(self):
        score, _ = derive_value_score({})
        self.assertEqual(score, 0)


class ProductFieldTests(unittest.TestCase):
    def test_descriptions_are_removed(self):
        cleaned = clean_product_fields(
            {
                "ai_exact_product_match": ["Tirzepatide", "5 g bottle"],
                "ai_related_opportunity": ["Bulk ingredient", "Semax", "Tirzepatide"],
            },
            detected_product="Tirzepatide",
        )
        self.assertEqual(cleaned["ai_exact_product_match"], ["Tirzepatide"])
        self.assertEqual(cleaned["ai_related_opportunity"], ["Semax"])


class PromptTests(unittest.TestCase):
    def test_prompt_asks_for_dimensions_not_a_total(self):
        from lead_scoring import SYSTEM_PROMPT

        self.assertIn("dimension_scores", SYSTEM_PROMPT)
        self.assertIn("You do NOT decide the lead tier", SYSTEM_PROMPT)
        # The V3 field must be gone: the code owns the tier now.
        self.assertNotIn('"ai_priority_score": 0', SYSTEM_PROMPT)

    def test_persona_prompt_excludes_scoring_schema(self):
        from lead_scoring import PERSONA_PROMPT

        self.assertNotIn("dimension_scores", PERSONA_PROMPT)
        self.assertIn("Lead Screening Agent", PERSONA_PROMPT)
        # Directory flows still split on this sentence.
        self.assertIn("Extract contact details", PERSONA_PROMPT)


if __name__ == "__main__":
    unittest.main()
