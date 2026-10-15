from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import os
from dotenv import load_dotenv

from app.db import get_connection
from app.sync_engine import sync_fda_503b_facilities

load_dotenv()


FDA_503B_WEBHOOK_URL = os.getenv(
    "WECOM_FDA_503B_WEBHOOK_URL"
)


def main():
    if not FDA_503B_WEBHOOK_URL:
        raise RuntimeError(
            "WECOM_FDA_503B_WEBHOOK_URL is not configured"
        )

    with get_connection() as conn:
        sync_fda_503b_facilities(
            conn,
            FDA_503B_WEBHOOK_URL,
        )


if __name__ == "__main__":
    main()
