from app.intelligence.collectors.openfda.client import (
    request_openfda,
)


ENDPOINT = "/drug/ndc.json"


def search_ndc(
    product_name: str,
    limit: int = 50,
):
    """
    Search FDA NDC Directory by generic name.
    """

    search = f'generic_name:"{product_name}"'

    return request_openfda(
        endpoint=ENDPOINT,
        search=search,
        limit=limit,
    )

def classify_ndc_signal(
    marketing_category: str | None,
    product_type: str | None,
):
    category = (
        marketing_category or ""
    ).upper()

    product = (
        product_type or ""
    ).upper()

    if (
        "HUMAN PRESCRIPTION COMPOUNDING"
        in category
    ):
        return (
            "compounding",
            "ndc_compounding_bulk",
        )

    if "BULK INGREDIENT" in category:
        return (
            "supply",
            "ndc_bulk_ingredient",
        )

    if "FURTHER PROCESSING" in category:
        return (
            "supply",
            "ndc_further_processing",
        )

    if (
        category == "NDA"
        or "HUMAN PRESCRIPTION DRUG"
        in product
    ):
        return (
            "commercial",
            "ndc_market_listing",
        )

    return (
        "regulatory",
        "ndc_listing",
    )

def extract_ndc_signals(
    product_name: str,
    response_data: dict,
):
    signals = []
    seen = set()

    for record in response_data.get(
        "results",
        []
    ):
        product_ndc = record.get(
            "product_ndc"
        )

        labeler_name = record.get(
            "labeler_name"
        )

        if not labeler_name:
            continue

        generic_name = record.get(
            "generic_name"
        )

        brand_name = record.get(
            "brand_name"
        )

        dosage_form = record.get(
            "dosage_form"
        )

        route = record.get(
            "route",
            []
        )

        marketing_category = record.get(
            "marketing_category"
        )

        source_record_id = (
            f"{product_ndc}|{marketing_category}"
            if marketing_category
            else product_ndc
        )       

        product_type = record.get(
            "product_type"
        )

        evidence_parts = []

        if generic_name:
            evidence_parts.append(
                f"Generic name: {generic_name}"
            )

        if brand_name:
            evidence_parts.append(
                f"Brand name: {brand_name}"
            )

        if dosage_form:
            evidence_parts.append(
                f"Dosage form: {dosage_form}"
            )

        if route:
            evidence_parts.append(
                "Route: "
                + ", ".join(route)
            )

        if marketing_category:
            evidence_parts.append(
                "Marketing category: "
                + marketing_category
            )

        if product_type:
            evidence_parts.append(
                "Product type: "
                + product_type
            )
        signal_category, signal_type = (
            classify_ndc_signal(
                marketing_category,
                product_type,
            )
        )
        dedupe_key = (
            labeler_name,
            product_ndc,
            marketing_category,
        )

        if dedupe_key in seen:
            continue

        seen.add(dedupe_key)      
          
        signal = {
            "product_name":
                product_name,

            "company_name":
                labeler_name,

            "signal_category":
                signal_category,

            "signal_type":
                signal_type,

            "signal_source":
                "openFDA_NDC",

            "jurisdiction":
                "US",

            "source_record_id":
                source_record_id,

            "source_url":
                "https://open.fda.gov/apis/drug/ndc/",

            "evidence":
                "; ".join(
                    evidence_parts
                ),

            "lead_score":
                40,

            "priority_level":
                "medium",

            "raw_data":
                record,
        }

        signals.append(signal)

    return signals
