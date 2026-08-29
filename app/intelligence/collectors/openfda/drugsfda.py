from app.intelligence.collectors.openfda.client import (
    request_openfda,
)


ENDPOINT = "/drug/drugsfda.json"


def search_drugsfda(
    product_name: str,
    limit: int = 20,
):
    """
    Search Drugs@FDA by active ingredient.
    """

    search = (
        f'products.active_ingredients.name:"{product_name}"'
    )

    return request_openfda(
        endpoint=ENDPOINT,
        search=search,
        limit=limit,
    )


def extract_drugsfda_signals(
    product_name: str,
    response_data: dict,
):
    signals = []

    for record in response_data.get(
        "results",
        []
    ):
        application_number = record.get(
            "application_number"
        )

        sponsor_name = record.get(
            "sponsor_name"
        )

        products = record.get(
            "products",
            []
        )

        if not sponsor_name:
            continue

        brand_names = []
        dosage_forms = []
        active_ingredients = []

        for product in products:

            brand_name = product.get(
                "brand_name"
            )

            if brand_name:
                brand_names.append(
                    brand_name
                )

            dosage_form = product.get(
                "dosage_form"
            )

            if dosage_form:
                dosage_forms.append(
                    dosage_form
                )

            for ingredient in product.get(
                "active_ingredients",
                []
            ):
                ingredient_name = (
                    ingredient.get("name")
                )

                if ingredient_name:
                    active_ingredients.append(
                        ingredient_name
                    )

        evidence_parts = []

        if application_number:
            evidence_parts.append(
                f"Application: {application_number}"
            )

        if brand_names:
            evidence_parts.append(
                "Brand names: "
                + ", ".join(
                    sorted(set(brand_names))
                )
            )

        if active_ingredients:
            evidence_parts.append(
                "Active ingredients: "
                + ", ".join(
                    sorted(
                        set(active_ingredients)
                    )
                )
            )

        if dosage_forms:
            evidence_parts.append(
                "Dosage forms: "
                + ", ".join(
                    sorted(set(dosage_forms))
                )
            )

        signal = {
            "product_name":
                product_name,

            "company_name":
                sponsor_name,

            "signal_category":
                "regulatory",

            "signal_type":
                "fda_application",

            "signal_source":
                "openFDA_DrugsFDA",

            "jurisdiction":
                "US",

            "source_record_id":
                application_number,

            "source_url":
                "https://open.fda.gov/apis/drug/drugsfda/",

            "evidence":
                "; ".join(
                    evidence_parts
                ),

            "lead_score":
                50,

            "priority_level":
                "medium",

            "raw_data":
                record,
        }

        signals.append(signal)

    return signals
