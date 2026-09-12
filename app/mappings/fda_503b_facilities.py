FDA_503B_FIELD_MAP = {
    "facility_name": "f0zppQ",
    "city": "fQdfB8",
    "state": "fzMHTk",
    "contact_name": "f3PDsr",
    "contact_phone": "fkjuxp",

    "initial_registration_date": "ffKq2a",
    "most_recent_registration_date": "fiUoez",

    "last_inspection": "fJQklx",

    "form_483_issued": "f0pcQt",
    "recall_conducted": "f54Wqt",
    "inspection_action": "fwT3io",

    "bulk_sterile": "fAk36u",

    "source_url": "f1l3i3",
    "source_key": "faYyN6",

    "is_active": "f8ApSP",
}


FDA_503B_FIELD_TYPES = {
    "facility_name": "text",
    "city": "text",
    "state": "text",
    "contact_name": "text",
    "contact_phone": "phone",

    "initial_registration_date": "date_time",
    "most_recent_registration_date": "date_time",

    # 企微这里请改成文本字段
    "last_inspection": "text",

    "form_483_issued": "text",
    "recall_conducted": "text",
    "inspection_action": "text",

    "bulk_sterile": "checkbox",

    "source_url": "url",
    "source_key": "text",

    "is_active": "checkbox",
}

# Optional until configured; the linking flow validates these before any writes.
import os
for _key, _env, _type in (
    ('ai_lead_record_ids', 'WECOM_FDA_503B_AI_LEAD_LINK_FIELD_ID', 'two_way_link_records'),
    ('entered_ai_screening', 'WECOM_FDA_503B_ENTERED_AI_FIELD_ID', 'checkbox'),
):
    if os.getenv(_env):
        FDA_503B_FIELD_MAP[_key] = os.getenv(_env)
        FDA_503B_FIELD_TYPES[_key] = _type
