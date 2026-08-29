from app.db import get_connection

from app.intelligence.repository import (
    start_intelligence_run,
    finish_intelligence_run,
)


def main():
    conn = get_connection()

    try:
        run_id = start_intelligence_run(
            conn,
            "TEST_PRODUCT",
            "TEST_SOURCE",
        )

        print(
            "Started run:",
            run_id,
        )

        finish_intelligence_run(
            conn,
            run_id,
            records_found=10,
            records_inserted=3,
            records_updated=7,
            records_unchanged=0,
        )

        print(
            "Finished run:",
            run_id,
        )

    finally:
        conn.close()


if __name__ == "__main__":
    main()
