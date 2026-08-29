from app.intelligence.collectors.openfda.ndc import (
    search_ndc,
    extract_ndc_signals,
)


def main():
    product_name = "Tirzepatide"

    data = search_ndc(
        product_name,
        limit=50,
    )

    signals = extract_ndc_signals(
        product_name,
        data,
    )

    print(
        f"\nFound {len(signals)} "
        f"NDC signals\n"
    )

    for signal in signals:
        print("=" * 70)
        print(
            "Company:",
            signal["company_name"]
        )
        print(
            "Product NDC:",
            signal["source_record_id"]
        )
        print(
            "Evidence:",
            signal["evidence"]
        )


if __name__ == "__main__":
    main()
