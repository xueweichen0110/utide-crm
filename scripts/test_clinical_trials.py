from app.intelligence.collectors.clinical_trials import (
    search_studies,
    extract_company_signals,
)


product = "MOTS-c"

data = search_studies(
    product,
    page_size=50,
)

signals = extract_company_signals(
    product,
    data,
)

signals = sorted(
    signals,
    key=lambda x: x.get(
        "lead_score",
        0
    ),
    reverse=True,
)

print(
    f"\nFound {len(signals)} signals\n"
)

for signal in signals:

    print(
        "=" * 70
    )

    print(
        "Company:",
        signal["company_name"]
    )

    print(
        "Sponsor class:",
        signal["sponsor_class"]
    )

    print(
        "Status:",
        signal["study_status"]
    )

    print(
        "US location:",
        signal["has_us_location"]
    )

    print(
        "Product intervention:",
        signal[
            "product_is_intervention"
        ]
    )

    print(
        "Interventions:",
        signal[
            "intervention_names"
        ]
    )

    print(
        "Lead score:",
        signal[
            "lead_score"
        ]
    )

    print(
        "Study:",
        signal["evidence"]
    )

    print(
        "URL:",
        signal["source_url"]
    )