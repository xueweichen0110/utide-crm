from app.intelligence.collectors.clinical_trials import (
    search_studies,
    extract_company_signals,
)

from app.intelligence.repository import (
    save_lead_signal,
    start_intelligence_run,
    finish_intelligence_run,
    fail_intelligence_run,
)


def research_product(
    conn,
    product_name: str,
):
    """
    Run the ClinicalTrials.gov intelligence collector
    for one product.

    This mirrors the openFDA path
    (`app.intelligence.repository.research_fda_product`):
    one `intelligence_runs` record is written per run,
    with `source_name='clinicaltrials.gov'`.
    """

    run_id = start_intelligence_run(
        conn,
        product_name,
        "clinicaltrials.gov",
    )

    try:
        raw_data = search_studies(
            product_name,
            page_size=50,
        )

        signals = extract_company_signals(
            product_name,
            raw_data,
        )

        inserted = 0
        updated = 0

        for signal in signals:
            save_result = save_lead_signal(
                conn,
                signal,
            )

            action = save_result.get(
                "action"
            )

            if action == "inserted":
                inserted += 1

            elif action == "updated":
                updated += 1

        finish_intelligence_run(
            conn,
            run_id,
            records_found=len(signals),
            records_inserted=inserted,
            records_updated=updated,
            records_unchanged=len(signals) - inserted - updated,
        )

    except Exception as exc:
        fail_intelligence_run(
            conn,
            run_id,
            str(exc),
        )

        raise

    high_priority = [
        signal
        for signal in signals
        if signal.get("priority_level") == "high"
    ]

    return {
        "product_name": product_name,
        "signals_found": len(signals),
        "signals_saved": len(signals),
        "signals_unchanged": len(signals) - inserted - updated,
        "high_priority_count": len(high_priority),
        "high_priority_companies": [
            signal["company_name"]
            for signal in high_priority
        ],
    }
