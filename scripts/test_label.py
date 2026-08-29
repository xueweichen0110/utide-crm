from app.intelligence.collectors.openfda.label import (
    search_labels,
    extract_label_signals,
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
        f"\nFound {len(signals)} "
        f"Product Label signals\n"
    )

    for signal in signals:
        print("=" * 70)

        print(
            "Company:",
            signal["company_name"]
        )

        print(
            "Label ID:",
            signal["source_record_id"]
        )

        print(
            "Evidence:",
            signal["evidence"]
        )


if __name__ == "__main__":
    main()
