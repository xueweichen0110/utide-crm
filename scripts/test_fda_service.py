from app.db import get_connection
from app.intelligence.service import (

    research_fda_product,

)
from app.intelligence.products import (
    ALL_MONITORED_PRODUCTS,
)

PRODUCTS = ALL_MONITORED_PRODUCTS


def main():
    conn = get_connection()

    try:
        for product_name in PRODUCTS:

            print(
                "\n"
                + "=" * 70
            )

            print(
                f"FDA RESEARCH: "
                f"{product_name}"
            )

            print(
                "=" * 70
            )

            result = (
                research_fda_product(
                    conn,
                    product_name,
                )
            )

            print(result)

    finally:
        conn.close()


if __name__ == "__main__":
    main()
