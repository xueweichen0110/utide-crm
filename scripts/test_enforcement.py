from app.intelligence.collectors.openfda.enforcement import (
    search_enforcement,
    extract_enforcement_signals,
)


def main():
    product_name = "Tirzepatide"

    data = search_enforcement(
        product_name,
        limit=50,
    )

    signals = extract_enforcement_signals(
        product_name,
        data,
    )

    print(
        f"\nFound {len(signals)} "
        f"FDA Enforcement signals\n"
    )

    for signal in signals:
        print("=" * 70)
        print(
            "Company:",
            signal["company_name"]
        )
        print(
            "Recall:",
            signal["source_record_id"]
        )
        print(
            "Evidence:",
            signal["evidence"]
        )


if __name__ == "__main__":
    main()
