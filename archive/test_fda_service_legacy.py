"""
归档脚本：openFDA 历史（死）实现的验证脚本。

来源：原 `scripts/test_fda_service.py`。因所测的
`research_fda_product` 实现已归档到
`archive/intelligence_service_fda_legacy.py`，本脚本随之归档并改指向归档实现。

注意：生产/FDA 链路请使用
`app.intelligence.repository.research_fda_product`
（经 `scripts/run_daily_intelligence.py` 调用）。
"""

from app.db import get_connection

from archive.intelligence_service_fda_legacy import (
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
