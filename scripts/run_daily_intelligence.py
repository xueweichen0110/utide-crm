from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.db import get_connection

from app.intelligence.products import (
    ALL_MONITORED_PRODUCTS,
)

from app.intelligence.service import (
    research_product,
)

from app.intelligence.repository import (
    research_fda_product,
)


def main():
    conn = get_connection()
    # Collection must address the same tables checked and migrated by the standalone runtime.
    try:
        with conn.cursor() as cur:
            cur.execute('SET search_path TO public')
        conn.commit()
    except Exception:
        conn.close()
        raise
    summary = {
        "products": len(ALL_MONITORED_PRODUCTS),
        "clinical_succeeded": 0,
        "clinical_failed": 0,
        "fda_succeeded": 0,
        "fda_failed": 0,
    }

    try:
        print("=" * 80)
        print("UTIDE DAILY MARKET INTELLIGENCE")
        print("=" * 80)

        for product_name in ALL_MONITORED_PRODUCTS:

            print()
            print("=" * 80)
            print(f"PRODUCT: {product_name}")
            print("=" * 80)

            # --------------------------------------------------
            # 1. ClinicalTrials.gov
            # --------------------------------------------------

            print("\n[ClinicalTrials.gov]")

            try:
                clinical_result = research_product(
                    conn,
                    product_name,
                )

                print(clinical_result)
                summary["clinical_succeeded"] += 1

            except Exception as exc:
                summary["clinical_failed"] += 1
                print(
                    "ClinicalTrials failed:",
                    str(exc),
                )

            # --------------------------------------------------
            # 2. FDA / openFDA
            # --------------------------------------------------

            print("\n[FDA / openFDA]")

            try:
                fda_result = research_fda_product(
                    conn,
                    product_name,
                )

                print(fda_result)
                if fda_result.get("errors"):
                    summary["fda_failed"] += 1
                else:
                    summary["fda_succeeded"] += 1

            except Exception as exc:
                summary["fda_failed"] += 1
                print(
                    "FDA research failed:",
                    str(exc),
                )

        print()
        print("=" * 80)
        print("DAILY INTELLIGENCE RUN FINISHED")
        print("=" * 80)
        print("SUMMARY:", summary)
        return summary

    finally:
        conn.close()


if __name__ == "__main__":
    main()
