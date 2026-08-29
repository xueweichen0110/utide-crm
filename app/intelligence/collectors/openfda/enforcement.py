from app.intelligence.collectors.openfda.client import (
    request_openfda,
)


ENDPOINT = "/drug/enforcement.json"


def search_enforcement(
    product_name: str,
    limit: int = 50,
):
    """
    Search FDA drug enforcement reports
    using product description.
    """

    search = (
        f'product_description:"{product_name}"'
    )

    return request_openfda(
        endpoint=ENDPOINT,
        search=search,
        limit=limit,
    )


def extract_enforcement_signals(
    product_name: str,
    response_data: dict,
):
    signals = []
    seen = set()

    for record in response_data.get(
        "results",
        []
    ):
        recall_number = record.get(
            "recall_number"
        )

        if not recall_number:
            continue

        recalling_firm = record.get(
            "recalling_firm"
        ) or "Unknown Firm"

        dedupe_key = (
            recalling_firm,
            recall_number,
        )

        if dedupe_key in seen:
            continue

        seen.add(dedupe_key)

        classification = record.get(
            "classification"
        )

        status = record.get(
            "status"
        )

        reason = record.get(
            "reason_for_recall"
        )

        description = record.get(
            "product_description"
        )

        recall_date = record.get(
            "recall_initiation_date"
        )

        distribution = record.get(
            "distribution_pattern"
        )

        evidence_parts = []

        if classification:
            evidence_parts.append(
                f"Classification: {classification}"
            )

        if status:
            evidence_parts.append(
                f"Status: {status}"
            )

        if recall_date:
            evidence_parts.append(
                f"Recall date: {recall_date}"
            )

        if reason:
            evidence_parts.append(
                f"Reason: {reason}"
            )

        if description:
            evidence_parts.append(
                f"Product: {description[:500]}"
            )

        if distribution:
            evidence_parts.append(
                f"Distribution: {distribution[:300]}"
            )

        signal = {
            "product_name":
                product_name,

            "company_name":
                recalling_firm,

            "signal_category":
                "quality",

            "signal_type":
                "fda_recall",

            "signal_source":
                "openFDA_Enforcement",

            "jurisdiction":
                "US",

            "source_record_id":
                recall_number,

            "source_url":
                "https://open.fda.gov/apis/drug/enforcement/",

            "evidence":
                "; ".join(
                    evidence_parts
                ),

            "lead_score":
                0,

            "priority_level":
                "medium",

            "raw_data":
                record,
        }

        signals.append(signal)

    return signals
