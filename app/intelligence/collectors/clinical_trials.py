import requests


BASE_URL = "https://clinicaltrials.gov/api/v2/studies"


def search_studies(
    query: str,
    page_size: int = 50,
):
    params = {
        "query.term": query,
        "pageSize": page_size,
        "format": "json",
    }

    response = requests.get(
        BASE_URL,
        params=params,
        timeout=30,
    )

    response.raise_for_status()

    return response.json()


def extract_company_signals(
    product_name: str,
    response_data: dict,
):
    signals = []

    studies = response_data.get(
        "studies",
        []
    )

    for study in studies:

        protocol = study.get(
            "protocolSection",
            {}
        )

        identification = protocol.get(
            "identificationModule",
            {}
        )

        sponsor_module = protocol.get(
            "sponsorCollaboratorsModule",
            {}
        )

        arms_module = protocol.get(
            "armsInterventionsModule",
            {}
        )

        interventions = arms_module.get(
            "interventions",
            []
        )

        intervention_names = []

        for intervention in interventions:
            name = intervention.get("name")

            if name:
                intervention_names.append(name)

        status_module = protocol.get(
            "statusModule",
            {}
        )

        contacts_locations = protocol.get(
            "contactsLocationsModule",
            {}
        )

        locations = contacts_locations.get(
            "locations",
            []
        )

        us_locations = [
            location
            for location in locations
            if location.get("country") == "United States"
        ]

        nct_id = identification.get(
            "nctId"
        )

        title = identification.get(
            "briefTitle"
        )

        lead_sponsor = sponsor_module.get(
            "leadSponsor",
            {}
        )

        sponsor_name = lead_sponsor.get(
            "name"
        )

        sponsor_class = lead_sponsor.get(
            "class"
        )

        if not sponsor_name:
            continue

        is_product_intervention = (
            product_is_intervention(
                product_name,
                interventions,
            )
        )

        # First create the signal.
        signal = {
            "product_name": product_name,

            "company_name":
                sponsor_name,

            "signal_type":
                "clinical_trial",

            "signal_source":
                "clinicaltrials.gov",

            "source_record_id":
                nct_id,

            "source_url": (
                f"https://clinicaltrials.gov/study/{nct_id}"
                if nct_id
                else None
            ),

            "evidence":
                title,

            "trial_has_us_location":
             bool(us_locations),

            "has_us_location":
                bool(us_locations),

            "sponsor_class":
                sponsor_class,

            "study_status":
                status_module.get(
                    "overallStatus"
                ),

            "product_is_intervention":
                is_product_intervention,

            "intervention_names":
                intervention_names,

            "signal_category":
                "clinical",

            "jurisdiction":
                None,

            "raw_data":
                study,            
        }

        # Calculate signal score.
        signal["lead_score"] = (
            calculate_clinical_trial_score(
                signal
            )
        )

        # Assign priority based on score.
        signal["priority_level"] = (
            get_priority_level(
                signal["lead_score"]
            )
        )

        signals.append(signal)

    return signals

def calculate_clinical_trial_score(
    signal: dict,
) -> int:

    score = 0

    if (
        signal.get("sponsor_class")
        == "INDUSTRY"
    ):
        score += 40

    if signal.get(
        "product_is_intervention"
    ):
        score += 35

    if signal.get(
        "has_us_location"
    ):
        score += 15

    if signal.get(
        "study_status"
    ) in {
        "RECRUITING",
        "ACTIVE_NOT_RECRUITING",
        "NOT_YET_RECRUITING",
    }:
        score += 10

    return min(score, 100)

def get_priority_level(
    score: int,
) -> str:

    if score >= 80:
        return "high"

    if score >= 60:
        return "medium"

    if score >= 30:
        return "low"

    return "background"

def normalize_text(value: str) -> str:
    return (
        value.lower()
        .replace("-", "")
        .replace(" ", "")
        .strip()
    )


def product_is_intervention(
    product_name: str,
    interventions: list,
) -> bool:

    target = normalize_text(
        product_name
    )

    for intervention in interventions:

        name = intervention.get(
            "name",
            ""
        )

        normalized_name = (
            normalize_text(name)
        )

        if target in normalized_name:
            return True

    return False


