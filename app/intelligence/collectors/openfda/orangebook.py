from app.intelligence.collectors.openfda.client import (
    request_openfda,
)


ENDPOINT = "/drug/orangebook.json"


def search_orangebook_by_application(
    application_number: str,
    limit: int = 99,
):
    """
    Search Orange Book using an FDA application number.

    Examples:
        215866 -> Mounjaro
        217806 -> Zepbound
    """

    application_number = (
        str(application_number)
        .upper()
        .replace("NDA", "")
        .replace("ANDA", "")
        .strip()
    )

    search = (
        f"products.application_number:"
        f"{application_number}"
    )

    return request_openfda(
        endpoint=ENDPOINT,
        search=search,
        limit=limit,
    )


def _get_primary_product(record):
    products = record.get(
        "products",
        []
    )

    if not products:
        return {}

    return products[0]


def extract_orangebook_signals(
    product_name: str,
    response_data: dict,
):
    signals = []
    seen = set()

    for record in response_data.get(
        "results",
        []
    ):
        product = _get_primary_product(
            record
        )

        if not product:
            continue

        application_number = (
            product.get(
                "application_number"
            )
        )

        application_type = (
            product.get(
                "application_type"
            )
        )

        applicant = (
            product.get(
                "application_full_name"
            )
            or product.get(
                "application_name"
            )
            or "Unknown Applicant"
        )

        brand_name = product.get(
            "brand_name"
        )

        product_number = record.get(
            "product_number"
        )

        approval_date = record.get(
            "approval_date"
        )

        dosage_form = product.get(
            "dosage_form"
        )

        route = product.get(
            "route"
        )

        marketing_status = product.get(
            "marketing_status"
        )

        reference_listed_drug = (
            product.get(
                "reference_listed_drug"
            )
        )

        reference_standard = (
            product.get(
                "reference_standard"
            )
        )

        active_ingredients = []

        for ingredient in product.get(
            "active_ingredients",
            []
        ):
            name = ingredient.get(
                "name"
            )

            strength = ingredient.get(
                "strength"
            )

            if name and strength:
                active_ingredients.append(
                    f"{name} {strength}"
                )

            elif name:
                active_ingredients.append(
                    name
                )

        #
        # 1. Orange Book product signal
        #

        product_source_id = (
            f"{application_type}|"
            f"{application_number}|"
            f"product|"
            f"{product_number}"
        )

        product_key = (
            applicant,
            product_source_id,
        )

        if product_key not in seen:
            seen.add(product_key)

            evidence_parts = []

            if application_number:
                evidence_parts.append(
                    f"Application: "
                    f"{application_type}"
                    f"{application_number}"
                )

            if brand_name:
                evidence_parts.append(
                    f"Brand: {brand_name}"
                )

            if active_ingredients:
                evidence_parts.append(
                    "Active ingredients: "
                    + ", ".join(
                        active_ingredients
                    )
                )

            if dosage_form:
                evidence_parts.append(
                    f"Dosage form: "
                    f"{dosage_form}"
                )

            if route:
                evidence_parts.append(
                    f"Route: {route}"
                )

            if approval_date:
                evidence_parts.append(
                    f"Approval date: "
                    f"{approval_date}"
                )

            if marketing_status:
                evidence_parts.append(
                    f"Marketing status: "
                    f"{marketing_status}"
                )

            if (
                reference_listed_drug
                is not None
            ):
                evidence_parts.append(
                    "Reference listed drug: "
                    f"{reference_listed_drug}"
                )

            if (
                reference_standard
                is not None
            ):
                evidence_parts.append(
                    "Reference standard: "
                    f"{reference_standard}"
                )

            signals.append(
                {
                    "product_name":
                        product_name,

                    "company_name":
                        applicant,

                    "signal_category":
                        "regulatory",

                    "signal_type":
                        "orangebook_product",

                    "signal_source":
                        "openFDA_OrangeBook",

                    "jurisdiction":
                        "US",

                    "source_record_id":
                        product_source_id,

                    "source_url":
                        (
                            "https://open.fda.gov/"
                            "apis/drug/orangebook/"
                        ),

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
            )

        #
        # 2. Patent signals
        #

        for patent in record.get(
            "patents",
            []
        ):
            patent_number = (
                patent.get(
                    "patent_number"
                )
            )

            if not patent_number:
                continue

            expiration_date = (
                patent.get(
                    "expiration_date"
                )
            )

            use_code = patent.get(
                "patent_use_code"
            )

            drug_substance_flag = (
                patent.get(
                    "drug_substance_flag"
                )
            )

            drug_product_flag = (
                patent.get(
                    "drug_product_flag"
                )
            )

            submission_date = (
                patent.get(
                    "patent_submission_date"
                )
            )

            #
            # The same patent can appear under
            # multiple product strengths/use codes.
            #
            patent_source_id = (
                f"{application_type}|"
                f"{application_number}|"
                f"patent|"
                f"{patent_number}|"
                f"{use_code or ''}"
            )

            patent_key = (
                applicant,
                patent_source_id,
            )

            if patent_key in seen:
                continue

            seen.add(
                patent_key
            )

            evidence_parts = [
                (
                    f"Application: "
                    f"{application_type}"
                    f"{application_number}"
                ),
                (
                    f"Patent: "
                    f"{patent_number}"
                ),
            ]

            if expiration_date:
                evidence_parts.append(
                    f"Expiration: "
                    f"{expiration_date}"
                )

            if use_code:
                evidence_parts.append(
                    f"Use code: "
                    f"{use_code}"
                )

            if submission_date:
                evidence_parts.append(
                    f"Patent submitted: "
                    f"{submission_date}"
                )

            if drug_substance_flag:
                evidence_parts.append(
                    "Drug substance patent: Yes"
                )

            if drug_product_flag:
                evidence_parts.append(
                    "Drug product patent: Yes"
                )

            signals.append(
                {
                    "product_name":
                        product_name,

                    "company_name":
                        applicant,

                    "signal_category":
                        "patent",

                    "signal_type":
                        "orangebook_patent",

                    "signal_source":
                        "openFDA_OrangeBook",

                    "jurisdiction":
                        "US",

                    "source_record_id":
                        patent_source_id,

                    "source_url":
                        (
                            "https://open.fda.gov/"
                            "apis/drug/orangebook/"
                        ),

                    "evidence":
                        "; ".join(
                            evidence_parts
                        ),

                    "lead_score":
                        0,

                    "priority_level":
                        "medium",

                    "raw_data":
                        patent,
                }
            )

        #
        # 3. Exclusivity signals
        #

        for exclusivity in record.get(
            "exclusivity",
            []
        ):
            code = exclusivity.get(
                "exclusivity_code"
            )

            expiration_date = (
                exclusivity.get(
                    "exclusivity_expiration_date"
                )
            )

            if not code:
                continue

            exclusivity_source_id = (
                f"{application_type}|"
                f"{application_number}|"
                f"exclusivity|"
                f"{code}|"
                f"{expiration_date or ''}"
            )

            exclusivity_key = (
                applicant,
                exclusivity_source_id,
            )

            if exclusivity_key in seen:
                continue

            seen.add(
                exclusivity_key
            )

            evidence_parts = [
                (
                    f"Application: "
                    f"{application_type}"
                    f"{application_number}"
                ),
                (
                    f"Exclusivity code: "
                    f"{code}"
                ),
            ]

            if expiration_date:
                evidence_parts.append(
                    f"Expiration: "
                    f"{expiration_date}"
                )

            signals.append(
                {
                    "product_name":
                        product_name,

                    "company_name":
                        applicant,

                    "signal_category":
                        "patent",

                    "signal_type":
                        "orangebook_exclusivity",

                    "signal_source":
                        "openFDA_OrangeBook",

                    "jurisdiction":
                        "US",

                    "source_record_id":
                        exclusivity_source_id,

                    "source_url":
                        (
                            "https://open.fda.gov/"
                            "apis/drug/orangebook/"
                        ),

                    "evidence":
                        "; ".join(
                            evidence_parts
                        ),

                    "lead_score":
                        0,

                    "priority_level":
                        "medium",

                    "raw_data":
                        exclusivity,
                }
            )

    return signals