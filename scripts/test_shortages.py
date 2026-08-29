from app.intelligence.collectors.openfda.shortages import (
    search_shortages,
    extract_shortage_signals,
)


def main():
    # product_name = "Tirzepatide"
    product_name = "Furosemide Injection"

    data = search_shortages(
        product_name,
        limit=50,
    )

    signals = extract_shortage_signals(
        product_name,
        data,
    )

    print(
        f"\nFound {len(signals)} "
        f"Drug Shortage signals\n"
    )

    for signal in signals:
        print("=" * 70)

        print(
            "Company:",
            signal["company_name"]
        )

        print(
            "Source ID:",
            signal["source_record_id"]
        )

        print(
            "Evidence:",
            signal["evidence"]
        )


if __name__ == "__main__":
    main()
