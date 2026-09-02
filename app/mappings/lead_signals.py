import os
from dotenv import load_dotenv


load_dotenv()


# LEAD_SIGNAL_FIELD_MAP = {
#     "product_name": "fNqRgx",
#     "company_name": "fSfoQl",
#     "signal_source": "fmRIdh",
#     "signal_type": "fKwkTM",
#     "source_record_id": "fGhFdl",
#     "study_status": "fRJGUz",
#     "product_is_intervention": "fyqgkF",
#     "trial_has_us_location": "fHWXou",
#     "lead_score": "fWTJfh",
#     "priority_level": "fMzPfn",
#     "evidence": "fhkUbh",
#     "source_url": "f6SXlL",
# }


# LEAD_SIGNAL_FIELD_TYPES = {
#     "product_name": "text",
#     "company_name": "text",
#     "signal_source": "single_select",
#     "signal_type": "single_select",
#     "source_record_id": "text",
#     "study_status": "single_select",
#     "product_is_intervention": "checkbox",
#     "trial_has_us_location": "checkbox",
#     "lead_score": "number",
#     "priority_level": "single_select",
#     "evidence": "text",
#     "source_url": "url",
# }

LEAD_SIGNAL_FIELD_MAP = {
    "market_intelligence_code": os.getenv(
        "WECOM_LEAD_SIGNALS_MARKET_INTELLIGENCE_CODE_FIELD_ID"
    ),
    "product_name": "fNqRgx",
    "company_name": "fSfoQl",

    "signal_category": "f2zOtw",
    "jurisdiction": "fetBx1",

    "signal_source": "fmRIdh",
    "signal_type": "fKwkTM",

    # ClinicalTrials-specific fields
    "source_record_id": "faoj1C",
    "study_status": "fRJGUz",
    "product_is_intervention": "fyqgkF",
    "trial_has_us_location": "fHWXou",

    "lead_score": "fWTJfh",
    "customer_fit_score": "fUjH7s",
    "priority_level": "fMzPfn",

    "evidence": "fhkUbh",
    "source_url": "f6SXlL",

    "is_new": "fN3ZyO",
    "is_reviewed": "f86qGL",
    "is_customer_candidate": "fC8eR9",
}


LEAD_SIGNAL_FIELD_TYPES = {
    "market_intelligence_code": "text",
    "product_name": "text",
    "company_name": "text",

    "signal_category": "single_select",
    "jurisdiction": "single_select",
    "source_record_id": "text",

    "signal_source": "single_select",
    "signal_type": "single_select",

    "study_status": "single_select",
    "product_is_intervention": "checkbox",
    "trial_has_us_location": "checkbox",

    "lead_score": "number",
    "customer_fit_score": "number",
    "priority_level": "single_select",

    "evidence": "text",
    "source_url": "url",

    "is_new": "checkbox",
    "is_reviewed": "checkbox",
    "is_customer_candidate": "checkbox",
}
