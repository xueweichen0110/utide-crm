import os
from dotenv import load_dotenv


load_dotenv()


OPTIONAL_LEAD_SCREENING_FIELDS = {
    'outreach_segment': os.getenv('WECOM_LEAD_SCREENING_SEGMENT_FIELD_ID'),
    'email_send_count': os.getenv('WECOM_LEAD_SCREENING_SEND_COUNT_FIELD_ID'),
    'email_delivery_status': os.getenv('WECOM_LEAD_SCREENING_DELIVERY_STATUS_FIELD_ID'),
    'email_reply_status': os.getenv('WECOM_LEAD_SCREENING_REPLY_STATUS_FIELD_ID'),
    'last_email_sent_at': os.getenv('WECOM_LEAD_SCREENING_LAST_SENT_AT_FIELD_ID'),
    'next_action': os.getenv('WECOM_LEAD_SCREENING_NEXT_ACTION_FIELD_ID'),
    'next_followup_at': os.getenv('WECOM_LEAD_SCREENING_NEXT_FOLLOWUP_FIELD_ID'),
    'outreach_owner_userid': os.getenv('WECOM_LEAD_SCREENING_OWNER_FIELD_ID'),
    'do_not_contact': os.getenv('WECOM_LEAD_SCREENING_DO_NOT_CONTACT_FIELD_ID'),
    'contact_source_url': os.getenv('WECOM_LEAD_SCREENING_CONTACT_SOURCE_FIELD_ID'),
    'outreach_campaign': os.getenv('WECOM_LEAD_SCREENING_CAMPAIGN_FIELD_ID'),
    "ai_priority_score": os.getenv(
        "WECOM_LEAD_SCREENING_AI_PRIORITY_SCORE_FIELD_ID"
    ),
    "ai_closed_customer_similarity": os.getenv(
        "WECOM_LEAD_SCREENING_CLOSED_CUSTOMER_SIMILARITY_FIELD_ID"
    ),
    "ai_similar_customer_archetype": os.getenv(
        "WECOM_LEAD_SCREENING_CUSTOMER_ARCHETYPE_FIELD_ID"
    ),
    "ai_similarity_reasons": os.getenv(
        "WECOM_LEAD_SCREENING_SIMILARITY_REASONS_FIELD_ID"
    ),
    "ai_channel_role": os.getenv(
        "WECOM_LEAD_SCREENING_CHANNEL_ROLE_FIELD_ID"
    ),
    "ai_recommended_outreach_angle": os.getenv(
        "WECOM_LEAD_SCREENING_OUTREACH_ANGLE_FIELD_ID"
    ),
    "ai_high_value_customer_similarity": os.getenv(
        "WECOM_LEAD_SCREENING_HIGH_VALUE_SIMILARITY_FIELD_ID"
    ),
    "ai_expected_value_band": os.getenv(
        "WECOM_LEAD_SCREENING_EXPECTED_VALUE_BAND_FIELD_ID"
    ),
    "ai_repeat_purchase_potential": os.getenv(
        "WECOM_LEAD_SCREENING_REPEAT_PURCHASE_POTENTIAL_FIELD_ID"
    ),
    "ai_channel_value_potential": os.getenv(
        "WECOM_LEAD_SCREENING_CHANNEL_VALUE_POTENTIAL_FIELD_ID"
    ),
    "ai_end_customer_value_potential": os.getenv(
        "WECOM_LEAD_SCREENING_END_CUSTOMER_VALUE_POTENTIAL_FIELD_ID"
    ),
    "ai_value_potential_score": os.getenv(
        "WECOM_LEAD_SCREENING_VALUE_SCORE_FIELD_ID"
    ),
    "ai_value_reasons": os.getenv(
        "WECOM_LEAD_SCREENING_VALUE_REASONS_FIELD_ID"
    ),
    "ai_attribution_confidence": os.getenv(
        "WECOM_LEAD_SCREENING_ATTRIBUTION_CONFIDENCE_FIELD_ID"
    ),
    "outreach_status": os.getenv(
        "WECOM_LEAD_SCREENING_OUTREACH_STATUS_FIELD_ID"
    ),
    "outreach_channel": os.getenv(
        "WECOM_LEAD_SCREENING_OUTREACH_CHANNEL_FIELD_ID"
    ),
    "contacted_at": os.getenv(
        "WECOM_LEAD_SCREENING_CONTACTED_AT_FIELD_ID"
    ),
    "responded_at": os.getenv(
        "WECOM_LEAD_SCREENING_RESPONDED_AT_FIELD_ID"
    ),
    "response_sentiment": os.getenv(
        "WECOM_LEAD_SCREENING_RESPONSE_SENTIMENT_FIELD_ID"
    ),
    "qualified_response": os.getenv(
        "WECOM_LEAD_SCREENING_QUALIFIED_RESPONSE_FIELD_ID"
    ),
    "outcome_notes": os.getenv(
        "WECOM_LEAD_SCREENING_OUTCOME_NOTES_FIELD_ID"
    ),
    "contact_name": os.getenv("WECOM_LEAD_SCREENING_CONTACT_NAME_FIELD_ID"),
    "contact_email": os.getenv("WECOM_LEAD_SCREENING_CONTACT_EMAIL_FIELD_ID"),
    "contact_phone": os.getenv("WECOM_LEAD_SCREENING_CONTACT_PHONE_FIELD_ID"),
    "contact_whatsapp": os.getenv(
        "WECOM_LEAD_SCREENING_WHATSAPP_FIELD_ID", "fcCcn1"
    ),
    "linkedin_url": os.getenv(
        "WECOM_LEAD_SCREENING_LINKEDIN_FIELD_ID", "f2vwKK"
    ),
    "company_website": os.getenv("WECOM_LEAD_SCREENING_COMPANY_WEBSITE_FIELD_ID"),
    "company_address": os.getenv(
        "WECOM_LEAD_SCREENING_COMPANY_ADDRESS_FIELD_ID"
    ),
    "ai_outreach_email_subject": os.getenv("WECOM_LEAD_SCREENING_EMAIL_SUBJECT_FIELD_ID"),
    "ai_outreach_email_body": os.getenv("WECOM_LEAD_SCREENING_EMAIL_BODY_FIELD_ID"),
}


LEAD_SCREENING_FIELD_MAP = {
    "market_intelligence_code": os.getenv(
        "WECOM_LEAD_SCREENING_MARKET_INTELLIGENCE_CODE_FIELD_ID"
    ),
    "market_intelligence_record_ids": os.getenv(
        "WECOM_LEAD_SCREENING_MARKET_INTELLIGENCE_LINK_FIELD_ID"
    ),
    "company_name": "fPMGcR",
    "source": "fa6nzk",
    "screened_at": "fwump4",
    "prompt_version": "fOvf87",
    "model_name": "fEmVMh",

    "ai_customer_type": "f5qlPA",
    "ai_qualification": "fEJbe6",
    "ai_exact_product_match": "f0xken",
    "ai_related_opportunity": "f6t0wo",
    "ai_external_sourcing": "fH6ieG",
    "ai_demand_evidence": "feg0IY",
    "ai_contactability": "fH9gJZ",
    "ai_commercial_fit": "f2cyTk",
    "ai_lead_tier": "fpivOE",
    "ai_confidence": "fqkLQK",

    "ai_primary_reason": "fkbEPB",
    "ai_information_gaps": "fgQyWG",
    "ai_evidence": "fwLIh1",

    "crm_relationship": "fOJOzF",

    "human_customer_type": "fssu2r",
    "human_product_match": "fKLwVG",
    "human_commercial_fit": "fIBEny",
    "human_lead_tier": "fplFe8",
    "human_confidence": "fxh6I2",

    "ai_judgment_correct": "fPXYZd",
    "correction_reason": "fPlvYj",
    "reviewer_userid": "fCZlVZ",
    "reviewed_at": "fURQWe",

    "should_enter_crm": "fp8lMx",
    "crm_customer_record_id": "fpocw3",
    **{
        db_field: field_id
        for db_field, field_id in OPTIONAL_LEAD_SCREENING_FIELDS.items()
        if field_id
    },
}


LEAD_SCREENING_FIELD_TYPES = {
    'outreach_segment': 'text',
    'email_send_count': 'number',
    'email_delivery_status': 'single_select',
    'email_reply_status': 'single_select',
    'last_email_sent_at': 'date_time',
    'next_action': 'text',
    'next_followup_at': 'date_time',
    'outreach_owner_userid': 'user',
    'do_not_contact': 'checkbox',
    'contact_source_url': 'url',
    'outreach_campaign': 'text',
    "market_intelligence_code": "text",
    "market_intelligence_record_ids": "two_way_link_records",
    "company_name": "text",
    "source": "text",
    "screened_at": "date_time",
    "prompt_version": "text",
    "model_name": "text",

    "ai_customer_type": "text",
    "ai_qualification": "text",
    "ai_exact_product_match": "multiple_select",
    "ai_related_opportunity": "multiple_select",
    "ai_external_sourcing": "single_select",
    "ai_demand_evidence": "text",
    "ai_contactability": "text",
    "ai_commercial_fit": "single_select",
    "ai_lead_tier": "single_select",
    "ai_confidence": "single_select",

    "ai_primary_reason": "text",
    "ai_information_gaps": "text",
    "ai_evidence": "text",

    "crm_relationship": "single_select",

    "human_customer_type": "multiple_select",
    "human_product_match": "multiple_select",
    "human_commercial_fit": "single_select",
    "human_lead_tier": "single_select",
    "human_confidence": "single_select",

    "ai_judgment_correct": "single_select",
    "correction_reason": "text",
    "reviewer_userid": "user",
    "reviewed_at": "date_time",

    "should_enter_crm": "single_select",
    "crm_customer_record_id": "two_way_link_records",
    "ai_priority_score": "number",
    "ai_closed_customer_similarity": "single_select",
    "ai_similar_customer_archetype": "single_select",
    "ai_similarity_reasons": "text",
    "ai_channel_role": "single_select",
    "ai_recommended_outreach_angle": "text",
    "ai_high_value_customer_similarity": "single_select",
    "ai_expected_value_band": "single_select",
    "ai_repeat_purchase_potential": "single_select",
    "ai_channel_value_potential": "single_select",
    "ai_end_customer_value_potential": "single_select",
    "ai_value_potential_score": "number",
    "ai_value_reasons": "text",
    "ai_attribution_confidence": "single_select",
    "outreach_status": "single_select",
    "outreach_channel": "single_select",
    "contacted_at": "date_time",
    "responded_at": "date_time",
    "response_sentiment": "single_select",
    "qualified_response": "checkbox",
    "outcome_notes": "text",
    "contact_name": "text",
    "contact_email": "email",
    "contact_phone": "phone",
    "contact_whatsapp": "text",
    "linkedin_url": "url",
    "company_website": "url",
    "company_address": "text",
    "ai_outreach_email_subject": "text",
    "ai_outreach_email_body": "text",
}

# FDA links are supplied only by the source-linking flow, never cleared by other syncs.
LEAD_SCREENING_FIELD_MAP['fda_record_ids'] = os.getenv(
    'WECOM_LEAD_SCREENING_FDA_LINK_FIELD_ID', 'f1e6un')
LEAD_SCREENING_FIELD_TYPES['fda_record_ids'] = 'two_way_link_records'
