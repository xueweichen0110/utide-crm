"""Batch-relative ranking for lead scores.

Absolute tiers (``decide_grade``) answer one question: *is this worth S/A/B on
its own merits?* When a whole batch rests on thin evidence, almost every row
fails the absolute thresholds and the ordering disappears — 83% capped at C in
the 360-row run.

Relative tiers answer a different question: *inside this batch, who should we
look at first?* They are computed from the score distribution, not from a
rubric, so they never disagree with the stored score — they only re-cut it.

Two things this module deliberately does NOT do:

- It never writes a customer grade. A relative tier is a queue position; the
  same company moves tiers when the batch changes.
- It never rescales the score. The absolute score stays the audit trail.
"""

from __future__ import annotations

DEFAULT_CUTS = (90, 75, 50, 25)
# Deliberately not S/A/B/C: a company can be "absolute C, relative R1" and the
# two labels must never be confused in a report or a CRM field.
DEFAULT_LABELS = ("R1", "R2", "R3", "R4", "R5")

# Below this p90-p25 spread the batch is too flat to rank meaningfully.
DEFAULT_MIN_SPREAD = 5.0


def _percentile(sorted_values, q):
    """Linear-interpolated percentile on an ascending list. ``q`` is 0-100."""
    if not sorted_values:
        raise ValueError("cannot take a percentile of an empty list")
    if len(sorted_values) == 1:
        return float(sorted_values[0])

    position = (len(sorted_values) - 1) * (q / 100.0)
    lower = int(position)
    upper = min(lower + 1, len(sorted_values) - 1)
    fraction = position - lower
    return float(
        sorted_values[lower] + (sorted_values[upper] - sorted_values[lower]) * fraction
    )


def describe(scores):
    """Distribution summary used to justify (or refuse) relative tiers."""
    if not scores:
        raise ValueError("scores must not be empty")

    values = sorted(float(score) for score in scores)
    p25 = _percentile(values, 25)
    p50 = _percentile(values, 50)
    p75 = _percentile(values, 75)
    p90 = _percentile(values, 90)

    return {
        "count": len(values),
        "min": values[0],
        "p25": round(p25, 2),
        "p50": round(p50, 2),
        "p75": round(p75, 2),
        "p90": round(p90, 2),
        "max": values[-1],
        "mean": round(sum(values) / len(values), 2),
        "spread_p90_p25": round(p90 - p25, 2),
    }


def _tier_for(score, cut_points, labels):
    for cut, label in zip(cut_points, labels):
        if score >= cut:
            return label
    return labels[-1]


def relative_tiers(
    scores,
    *,
    cuts=DEFAULT_CUTS,
    labels=DEFAULT_LABELS,
    min_spread=DEFAULT_MIN_SPREAD,
):
    """Cut one batch of scores into relative tiers by percentile.

    ``cuts`` are percentiles (high to low); ``labels`` has one more entry than
    ``cuts`` — the last label is the bottom bucket.

    Returns ``{"stats", "cut_points", "labels", "items", "usable"}``.
    When the batch is too flat (``spread_p90_p25 < min_spread``) every item gets
    ``relative_tier = None`` and ``usable = False``: ranking a flat batch would
    invent differences that are not in the data.
    """
    if len(labels) != len(cuts) + 1:
        raise ValueError("labels must have exactly one more entry than cuts")

    values = [float(score) for score in scores]
    stats = describe(values)
    cut_points = [_percentile(sorted(values), cut) for cut in cuts]
    usable = stats["spread_p90_p25"] >= min_spread

    items = []
    for score in values:
        items.append({
            "score": score,
            "relative_tier": _tier_for(score, cut_points, labels) if usable else None,
        })

    return {
        "stats": stats,
        "cut_points": [round(point, 2) for point in cut_points],
        "labels": list(labels),
        "items": items,
        "usable": usable,
        "reason": None if usable else "low_dispersion",
    }


def relative_tiers_for_rows(
    rows,
    *,
    score_key="ai_priority_score",
    key_field="key",
    **kwargs,
):
    """Convenience wrapper for records: keeps the caller's key next to the tier."""
    scores = [row.get(score_key) for row in rows]
    if any(score is None for score in scores):
        raise ValueError(f"every row must carry {score_key}")

    result = relative_tiers(scores, **kwargs)

    enriched = []
    for row, item in zip(rows, result["items"]):
        enriched.append({
            key_field: row.get(key_field),
            score_key: item["score"],
            "relative_tier": item["relative_tier"],
        })

    result["items"] = enriched
    return result


__all__ = [
    "DEFAULT_CUTS",
    "DEFAULT_LABELS",
    "DEFAULT_MIN_SPREAD",
    "describe",
    "relative_tiers",
    "relative_tiers_for_rows",
]
