import os

from dotenv import load_dotenv

from app.db import get_connection
from app.sync_engine import (
    sync_sales_activity_by_code,
)

load_dotenv()

SALES_ACTIVITIES_WEBHOOK_URL = os.getenv(
    "WECOM_SALES_ACTIVITIES_WEBHOOK_URL"
)


def main():
    if not SALES_ACTIVITIES_WEBHOOK_URL:
        raise RuntimeError(
            "WECOM_SALES_ACTIVITIES_WEBHOOK_URL is not configured."
        )

    print("=" * 70)
    print("SALES ACTIVITY SYNC TEST")
    print("=" * 70)
    print("Activity: DBACT-000010")
    print()

    with get_connection() as conn:
        sync_sales_activity_by_code(
            conn,
            SALES_ACTIVITIES_WEBHOOK_URL,
            "DBACT-000010",
        )

    print()
    print("=" * 70)
    print("TEST FINISHED")
    print("=" * 70)


if __name__ == "__main__":
    main()
