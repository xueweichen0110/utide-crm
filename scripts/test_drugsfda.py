from app.intelligence.collectors.openfda.drugsfda import (
    search_drugsfda,
    extract_drugsfda_signals,
)


def main():
    product_name = "Tirzepatide"

    data = search_drugsfda(
        product_name,
        limit=20,
    )

    signals = extract_drugsfda_signals(
        product_name,
        data,
    )

    print(
        f"\nFound {len(signals)} "
        f"Drugs@FDA signals\n"
    )

    for signal in signals:
        print("=" * 70)

        print(
            "Company:",
            signal["company_name"],
        )

        print(
            "Application:",
            signal["source_record_id"],
        )

        print(
            "Category:",
            signal["signal_category"],
        )

        print(
            "Type:",
            signal["signal_type"],
        )

        print(
            "Evidence:",
            signal["evidence"],
        )


if __name__ == "__main__":
    main()
