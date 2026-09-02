import os

from dotenv import load_dotenv

from app.db import get_connection
from app.sync_engine import sync_lead_screening_results


load_dotenv()


LEAD_SCREENING_RESULTS_WEBHOOK_URL = os.getenv(
    "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL"
)


def main():
    if not LEAD_SCREENING_RESULTS_WEBHOOK_URL:
        raise RuntimeError(
            "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL "
            "is not configured."
        )

    print("=" * 70)
    print("LEAD SCREENING RESULTS SYNC TEST")
    print("=" * 70)

    with get_connection() as conn:
        sync_lead_screening_results(
            conn,
            LEAD_SCREENING_RESULTS_WEBHOOK_URL,
        )

    print("=" * 70)
    print("TEST FINISHED")
    print("=" * 70)


if __name__ == "__main__":
    main()
