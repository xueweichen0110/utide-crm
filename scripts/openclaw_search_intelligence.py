import argparse
import json
import sys

from app.tools.intelligence import (
    search_intelligence,
)


from decimal import Decimal


def serialize_value(value):
    if value is None:
        return None

    if isinstance(value, Decimal):
        return float(value)

    if hasattr(value, "isoformat"):
        return value.isoformat()

    return value


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--product-name",
        default=None,
    )

    parser.add_argument(
        "--company-name",
        default=None,
    )

    parser.add_argument(
        "--signal-category",
        default=None,
    )

    parser.add_argument(
        "--signal-source",
        default=None,
    )

    parser.add_argument(
        "--jurisdiction",
        default=None,
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=20,
    )

    args = parser.parse_args()

    try:
        results = search_intelligence(
            product_name=args.product_name,
            company_name=args.company_name,
            signal_category=args.signal_category,
            signal_source=args.signal_source,
            jurisdiction=args.jurisdiction,
            limit=args.limit,
        )

        clean_results = []

        for row in results:
            clean_results.append(
                {
                    key: serialize_value(value)
                    for key, value in row.items()
                }
            )

        print(
            json.dumps(
                {
                    "success": True,
                    "count": len(clean_results),
                    "results": clean_results,
                },
                ensure_ascii=False,
            )
        )

    except Exception as exc:
        print(
            json.dumps(
                {
                    "success": False,
                    "error": str(exc),
                },
                ensure_ascii=False,
            )
        )

        sys.exit(1)


if __name__ == "__main__":
    main()
