from app.intelligence.collectors.openfda.client import (
    request_openfda,
)


ENDPOINT = "/drug/label.json"


def search_labels(
    product_name: str,
    limit: int = 50,
):
    """
    Search openFDA Product Labeling by substance name.
    """

    search = (
        f'openfda.substance_name:"{product_name}"'
    )

    return request_openfda(
        endpoint=ENDPOINT,
        search=search,
        limit=limit,
    )


def _first(value):
    if not value:
        return None

    if isinstance(value, list):
        return value[0] if value else None

    return value


def _join_values(value):
    if not value:
        return None

    if isinstance(value, list):
        return ", ".join(
            str(item)
            for item in value
            if item
        )

    return str(value)


def extract_label_signals(
    product_name: str,
    response_data: dict,
):
    signals = []
    seen = set()

    for record in response_data.get(
        "results",
        []
    ):
        openfda = record.get(
            "openfda",
            {}
        )

        manufacturer_name = _first(
            openfda.get("manufacturer_name")
        )

        if not manufacturer_name:
            manufacturer_name = (
                "Unknown Manufacturer"
            )

        brand_name = _join_values(
            openfda.get("brand_name")
        )

        generic_name = _join_values(
            openfda.get("generic_name")
        )

        substance_name = _join_values(
            openfda.get("substance_name")
        )

        route = _join_values(
            openfda.get("route")
        )

        product_ndc = _join_values(
            openfda.get("product_ndc")
        )

        set_id = record.get("set_id")

        id_value = record.get("id")

        source_record_id = (
            set_id
            or id_value
            or product_ndc
        )

        if not source_record_id:
            continue

        dedupe_key = (
            manufacturer_name,
            source_record_id,
        )

        if dedupe_key in seen:
            continue

        seen.add(dedupe_key)

        indications = _join_values(
            record.get(
                "indications_and_usage"
            )
        )

        dosage = _join_values(
            record.get(
                "dosage_and_administration"
            )
        )

        warnings = _join_values(
            record.get("warnings")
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

        if substance_name:
            evidence_parts.append(
                f"Substance: {substance_name}"
            )

        if route:
            evidence_parts.append(
                f"Route: {route}"
            )

        if product_ndc:
            evidence_parts.append(
                f"Product NDC: {product_ndc}"
            )

        if indications:
            evidence_parts.append(
                "Indications: "
                + indications[:500]
            )

        signal = {
            "product_name":
                product_name,

            "company_name":
                manufacturer_name,

            "signal_category":
                "regulatory",

            "signal_type":
                "product_label",

            "signal_source":
                "openFDA_Label",

            "jurisdiction":
                "US",

            "source_record_id":
                source_record_id,

            "source_url":
                "https://open.fda.gov/apis/drug/label/",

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
