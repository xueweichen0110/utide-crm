from app.db import get_connection

from app.intelligence.collectors.openfda.label import (
    search_labels,
    extract_label_signals,
)

from app.intelligence.repository import (
    save_lead_signal,
)


def main():
    product_name = "Tirzepatide"

    data = search_labels(
        product_name,
        limit=50,
    )

    signals = extract_label_signals(
        product_name,
        data,
    )

    print(
        f"Found {len(signals)} "
        f"Product Label signals"
    )

    conn = get_connection()

    try:
        saved = 0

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
                    signal["company_name"],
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
