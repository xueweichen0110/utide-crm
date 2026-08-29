from app.intelligence.collectors.openfda.orangebook import (
    search_orangebook_by_application,
    extract_orangebook_signals,
)


APPLICATIONS = [
    "215866",
    "217806",
]


def main():
    product_name = "Tirzepatide"

    all_signals = []

    for application_number in APPLICATIONS:

        print(
            "\n"
            + "=" * 70
        )

        print(
            f"APPLICATION: "
            f"{application_number}"
        )

        data = (
            search_orangebook_by_application(
                application_number,
                limit=99,
            )
        )

        raw_count = len(
            data.get(
                "results",
                []
            )
        )

        print(
            f"Raw Orange Book records: "
            f"{raw_count}"
        )

        signals = (
            extract_orangebook_signals(
                product_name,
                data,
            )
        )

        print(
            f"Normalized signals: "
            f"{len(signals)}"
        )

        all_signals.extend(
            signals
        )

        for signal in signals:
            print("-" * 70)

            print(
                "Company:",
                signal["company_name"]
            )

            print(
                "Type:",
                signal["signal_type"]
            )

            print(
                "Source ID:",
                signal["source_record_id"]
            )

            print(
                "Evidence:",
                signal["evidence"]
            )

    print(
        "\n"
        + "=" * 70
    )

    print(
        f"TOTAL NORMALIZED SIGNALS: "
        f"{len(all_signals)}"
    )


if __name__ == "__main__":
    main()