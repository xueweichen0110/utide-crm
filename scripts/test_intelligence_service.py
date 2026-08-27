from app.db import get_connection
from app.intelligence.service import research_product


PRODUCTS = [
    "MOTS-c",
    "KPV",
    "BPC-157",
    "TB-500",
    "Semax",
    "Selank",
    "Amycretin",
    "Retatrutide",
    "Tirzepatide",
    "Cagrilintide",
    "Eloralintide",
    "LL-37",
    "GHK-Cu",
    "Dihexa",
    "Melanotan II",
    "PEG-MGF"
]


def main():
    conn = get_connection()

    try:
        for product_name in PRODUCTS:

            print(
                f"\n{'=' * 70}"
            )
            print(
                f"Researching: {product_name}"
            )
            print(
                f"{'=' * 70}"
            )

            result = research_product(
                conn,
                product_name,
            )

            print(result)

    finally:
        conn.close()


if __name__ == "__main__":
    main()