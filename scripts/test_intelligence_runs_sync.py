import os

from dotenv import load_dotenv

from app.db import get_connection
from app.sync_engine import sync_intelligence_runs


load_dotenv()


INTELLIGENCE_RUNS_WEBHOOK_URL = os.getenv(
    "WECOM_INTELLIGENCE_RUNS_WEBHOOK_URL"
)


def main():
    if not INTELLIGENCE_RUNS_WEBHOOK_URL:
        raise RuntimeError(
            "WECOM_INTELLIGENCE_RUNS_WEBHOOK_URL "
            "is not configured."
        )

    print("=" * 70)
    print("INTELLIGENCE RUNS SYNC TEST")
    print("=" * 70)

    with get_connection() as conn:
        sync_intelligence_runs(
            conn,
            INTELLIGENCE_RUNS_WEBHOOK_URL,
        )

    print("=" * 70)
    print("TEST FINISHED")
    print("=" * 70)


if __name__ == "__main__":
    main()
