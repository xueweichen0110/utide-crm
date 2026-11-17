"""Conservative validation of the two product-array fields.

The model tends to fill ``ai_exact_product_match`` / ``ai_related_opportunity``
with package sizes, customer types or market segments. Both arrays are later
used for product-level reporting, so junk entries are removed here rather than
trusted from the prompt alone.
"""

from __future__ import annotations

# Fragments that indicate a description rather than a named product.
INVALID_TERMS = (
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
)


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [value]


def clean_product_fields(judgement, detected_product=None):
    """Return the judgement with both product arrays cleaned in place."""
    detected = (detected_product or "").strip()
    detected_lower = detected.lower()

    cleaned_exact = []
    for item in _as_list(judgement.get("ai_exact_product_match")):
        if not isinstance(item, str):
            continue
        item = item.strip()
        if not item:
            continue

        lower = item.lower()
        if any(term in lower for term in INVALID_TERMS):
            continue

        if detected:
            # Signal-driven scoring: the exact match must be the detected product.
            if lower == detected_lower:
                cleaned_exact.append(detected)
            continue

        # No detected product (generic reuse path): keep plausible named products.
        if item not in cleaned_exact:
            cleaned_exact.append(item)

    cleaned_related = []
    for item in _as_list(judgement.get("ai_related_opportunity")):
        if not isinstance(item, str):
            continue
        item = item.strip()
        if not item:
            continue
        lower = item.lower()
        if any(term in lower for term in INVALID_TERMS):
            continue
        if detected and lower == detected_lower:
            continue
        cleaned_related.append(item)

    judgement["ai_exact_product_match"] = cleaned_exact
    judgement["ai_related_opportunity"] = cleaned_related
    return judgement


__all__ = ["INVALID_TERMS", "clean_product_fields"]
