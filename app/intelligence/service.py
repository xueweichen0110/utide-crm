from app.intelligence.collectors.clinical_trials import (
    search_studies,
    extract_company_signals,
)

from app.intelligence.repository import (
    save_lead_signal,
)


def research_product(
    conn,
    product_name: str,
):
    raw_data = search_studies(
        product_name,
        page_size=50,
    )

    signals = extract_company_signals(
        product_name,
        raw_data,
    )

    inserted_or_updated = 0

    for signal in signals:
        record_id = save_lead_signal(
            conn,
            signal,
        )

        if record_id is not None:
            inserted_or_updated += 1

    high_priority = [
        signal
        for signal in signals
        if signal.get("priority_level") == "high"
    ]

    return {
        "product_name": product_name,
        "signals_found": len(signals),
        "signals_saved": inserted_or_updated,
        "high_priority_count": len(high_priority),
        "high_priority_companies": [
            signal["company_name"]
            for signal in high_priority
        ],
    }