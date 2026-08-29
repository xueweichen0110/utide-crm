from app.intelligence.collectors.openfda.client import (
    request_openfda,
)


ENDPOINT = "/drug/shortages.json"


def search_shortages(
    product_name: str,
    limit: int = 50,
):
    """
    Search FDA Drug Shortages by generic name.
    """

    search = (
        f'generic_name:"{product_name}"'
    )

    return request_openfda(
        endpoint=ENDPOINT,
        search=search,
        limit=limit,
    )


def extract_shortage_signals(
    product_name: str,
    response_data: dict,
):
    signals = []
    seen = set()

    for record in response_data.get(
        "results",
        []
    ):
        generic_name = record.get(
            "generic_name"
        )

        company_name = record.get(
            "company_name"
        ) or "Unknown Company"

        package_ndc = record.get(
            "package_ndc"
        )

        presentation = record.get(
            "presentation"
        )

        availability = record.get(
            "availability"
        )

        shortage_reason = record.get(
            "shortage_reason"
        )

        status = record.get(
            "status"
        )

        dosage_form = record.get(
            "dosage_form"
        )

        update_date = record.get(
            "update_date"
        )

        change_date = record.get(
            "change_date"
        )

        initial_posting_date = record.get(
            "initial_posting_date"
        )

        # Build a stable source ID.
        source_record_id = (
            package_ndc
            or (
                f"{company_name}|"
                f"{generic_name}|"
                f"{presentation}"
            )
        )

        dedupe_key = (
            company_name,
            source_record_id,
        )

        if dedupe_key in seen:
            continue

        seen.add(dedupe_key)

        evidence_parts = []

        if generic_name:
            evidence_parts.append(
                f"Generic name: {generic_name}"
            )

        if status:
            evidence_parts.append(
                f"Status: {status}"
            )

        if availability:
            evidence_parts.append(
                f"Availability: {availability}"
            )

        if shortage_reason:
            evidence_parts.append(
                f"Shortage reason: {shortage_reason}"
            )

        if dosage_form:
            evidence_parts.append(
                f"Dosage form: {dosage_form}"
            )

        if presentation:
            evidence_parts.append(
                f"Presentation: {presentation}"
            )

        if initial_posting_date:
            evidence_parts.append(
                f"Initial posting: {initial_posting_date}"
            )

        if update_date:
            evidence_parts.append(
                f"Updated: {update_date}"
            )

        signal = {
            "product_name":
                product_name,

            "company_name":
                company_name,

            "signal_category":
                "supply",

            "signal_type":
                "drug_shortage",

            "signal_source":
                "openFDA_Shortages",

            "jurisdiction":
                "US",

            "source_record_id":
                source_record_id,

            "source_url":
                "https://open.fda.gov/apis/drug/drugshortages/",

            "evidence":
                "; ".join(
                    evidence_parts
                ),

            # 暂时不要把 shortage 当成 customer score
            "lead_score":
                0,

            "priority_level":
                "medium",

            "raw_data":
                record,
        }

        signals.append(signal)

    return signals
