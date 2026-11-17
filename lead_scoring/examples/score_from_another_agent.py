"""Reuse the scoring rubric from any other agent session.

Two ways in, depending on who called the model:

1. ``grade_judgement`` — your agent already collected a V4 judgement (or you are
   re-grading a stored one). Pure rules, no network, no database.
2. ``score_evidence`` — your agent has evidence but no judgement yet. The
   package calls the model with the V4 prompt and grades the answer.

Run this file from the repository root:

    python lead_scoring/examples/score_from_another_agent.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Make the package importable when running the file directly.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from lead_scoring import grade_judgement, score_evidence  # noqa: E402

HERE = Path(__file__).resolve().parent


def from_existing_judgement():
    """Rules only: identical input always yields the same tier."""
    judgement = json.loads((HERE / "judgement.example.json").read_text(encoding="utf-8"))
    record = grade_judgement(judgement)

    print("== rules only ==")
    print("tier      :", record["ai_lead_tier"])
    print("score     :", record["ai_priority_score"])
    print("status    :", record["ai_screening_status"])
    print("value     :", record["ai_value_potential_score"])
    print("rules hit :", record["grade_reasons"] or "-")
    print("suggested :", record["ai_suggested_tier"], "(audit only, not used)")
    print("dims      :", record["dimension_scores"])
    return record


def from_evidence():
    """Full path: model call + grading. Requires the Kimi env config."""
    evidence = json.loads((HERE / "evidence.example.json").read_text(encoding="utf-8"))
    record = score_evidence(evidence)

    print("\n== evidence -> model -> grade ==")
    print("tier  :", record["ai_lead_tier"])
    print("score :", record["ai_priority_score"])
    print("reason:", record["ai_primary_reason"])
    return record


if __name__ == "__main__":
    from_existing_judgement()
    try:
        from_evidence()
    except (RuntimeError, ImportError) as exc:
        # Missing KIMI_API_KEY / LEAD_SCREENING_MODEL / openai SDK is expected
        # in a bare environment; the rules-only path above still works.
        print(f"\nmodel call skipped: {exc}")
