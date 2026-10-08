"""Read-only API and database readiness probe; never print connection secrets."""
import sys
from urllib.request import urlopen
from app.db import get_connection


def main():
    try:
        with urlopen("http://127.0.0.1:8000/health", timeout=2) as response:
            if response.status != 200:
                return 1
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                return 0 if cursor.fetchone() == (1,) else 1
    except Exception:
        return 1


if __name__ == "__main__":
    sys.exit(main())
