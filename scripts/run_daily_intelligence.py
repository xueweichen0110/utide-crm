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

            except Exception as exc:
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

            except Exception as exc:
                print(
                    "FDA research failed:",
                    str(exc),
                )

        print()
        print("=" * 80)
        print("DAILY INTELLIGENCE RUN FINISHED")
        print("=" * 80)

    finally:
        conn.close()


if __name__ == "__main__":
    main()
