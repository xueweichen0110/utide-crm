"""Command-line entry point for reusable lead scoring.

Examples
--------
Score an evidence payload with the model::

    python -m lead_scoring --input evidence.json --out record.json

Grade a judgement that another agent already collected (no model call)::

    python -m lead_scoring --judgement judgement.json

Print the rubric without scoring anything::

    python -m lead_scoring --rubric

The command writes one JSON object to stdout. Diagnostics go to stderr, so a
calling agent can parse stdout directly.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import (
    DIMENSION_LABEL,
    DIMENSION_MAX,
    MAX_TOTAL,
    PROMPT_VERSION,
    RULE_VERSION,
    TIER_THRESHOLDS,
    model_name,
)
from .engine import DEFAULT_TEMPERATURE, grade_judgement, score_evidence
from .rubric import REASON_LABELS


def _load_json(path):
    text = Path(path).read_text(encoding="utf-8")
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("input file must contain a JSON object")
    return data


def _rubric_payload():
    return {
        "rule_version": RULE_VERSION,
        "prompt_version": PROMPT_VERSION,
        "dimensions": [
            {
                "key": key,
                "label": DIMENSION_LABEL[key],
                "max": DIMENSION_MAX[key],
            }
            for key in DIMENSION_MAX
        ],
        "max_total": MAX_TOTAL,
        "tier_thresholds": [
            {"tier": tier, "min_total": threshold}
            for tier, threshold in TIER_THRESHOLDS
        ],
        "grade_reason_labels": REASON_LABELS,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m lead_scoring",
        description="Score a company with the shared lead-scoring rubric.",
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--input",
        help="Evidence JSON; the model is called and the result is graded.",
    )
    source.add_argument(
        "--judgement",
        help="Existing V4 model judgement JSON; graded without calling the model.",
    )
    source.add_argument(
        "--rubric",
        action="store_true",
        help="Print dimensions, thresholds and rule version, then exit.",
    )

    parser.add_argument("--out", help="Write the result JSON to this path as well.")
    parser.add_argument("--model", help="Override LEAD_SCREENING_MODEL.")
    parser.add_argument(
        "--temperature",
        type=float,
        default=DEFAULT_TEMPERATURE,
        help=f"Sampling temperature (default {DEFAULT_TEMPERATURE}).",
    )
    parser.add_argument(
        "--detected-product",
        help="Detected product name used to validate the product arrays.",
    )
    parser.add_argument("--pretty", action="store_true", help="Indent the output.")

    args = parser.parse_args(argv)

    try:
        if args.rubric:
            payload = _rubric_payload()
        elif args.judgement:
            judgement = _load_json(args.judgement)
            payload = grade_judgement(
                judgement,
                detected_product=args.detected_product,
            )
        else:
            evidence = _load_json(args.input)
            payload = score_evidence(
                evidence,
                model=args.model,
                temperature=args.temperature,
                detected_product=args.detected_product,
            )
    except Exception as exc:  # noqa: BLE001 - surfaced to the calling agent
        print(f"scoring failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    text = json.dumps(
        payload,
        ensure_ascii=False,
        indent=2 if args.pretty else None,
        default=str,
    )

    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")

    print(text)

    if not args.rubric:
        print(
            f"tier={payload.get('ai_lead_tier')} "
            f"score={payload.get('ai_priority_score')} "
            f"status={payload.get('ai_screening_status')} "
            f"model={args.model or model_name() or '-'} "
            f"rule={RULE_VERSION}",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
