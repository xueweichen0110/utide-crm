from app.db import get_connection

from app.intelligence.collectors.openfda.orangebook import (
    search_orangebook_by_application,
    extract_orangebook_signals,
)

from app.intelligence.repository import (
    save_lead_signal,
)


APPLICATIONS = [
    "215866",
    "217806",
]


def main():
    product_name = "Tirzepatide"

    conn = get_connection()

    try:
        saved = 0

        for application_number in APPLICATIONS:
            data = search_orangebook_by_application(
                application_number,
                limit=99,
            )

            signals = extract_orangebook_signals(
                product_name,
                data,
            )

            print(
                f"Application {application_number}: "
                f"{len(signals)} signals"
            )

            for signal in signals:
                save_result = save_lead_signal(
                    conn,
                    signal,
                )

                record_id = save_result["id"]
                action = save_result["action"]
                if record_id:
                    saved += 1

                    print(
                        "Saved:",
                        signal["signal_type"],
                        signal["source_record_id"],
                        "→ DB id",
                        record_id,
                    )

        print(
            f"\nSaved/upserted: {saved}"
        )

    finally:
        conn.close()


if __name__ == "__main__":
    main()
