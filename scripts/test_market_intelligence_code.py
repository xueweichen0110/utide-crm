import os

os.environ[
    "WECOM_LEAD_SIGNALS_MARKET_INTELLIGENCE_CODE_FIELD_ID"
] = "lead_signal_code_field"
os.environ[
    "WECOM_LEAD_SCREENING_MARKET_INTELLIGENCE_CODE_FIELD_ID"
] = "screening_code_field"
os.environ[
    "WECOM_LEAD_SCREENING_MARKET_INTELLIGENCE_LINK_FIELD_ID"
] = "screening_link_field"

from app.mappings.lead_screening_results import (
    LEAD_SCREENING_FIELD_MAP,
    LEAD_SCREENING_FIELD_TYPES,
)
from app.mappings.lead_signals import LEAD_SIGNAL_FIELD_MAP
from app.sync_engine import build_wecom_values


def main():
    assert LEAD_SIGNAL_FIELD_MAP["market_intelligence_code"] == (
        "lead_signal_code_field"
    )
    assert LEAD_SCREENING_FIELD_MAP["market_intelligence_record_ids"] == (
        "screening_link_field"
    )
    assert LEAD_SCREENING_FIELD_MAP["market_intelligence_code"] == (
        "screening_code_field"
    )
    assert LEAD_SCREENING_FIELD_TYPES["market_intelligence_code"] == "text"
    assert LEAD_SCREENING_FIELD_TYPES["market_intelligence_record_ids"] == (
        "two_way_link_records"
    )

    values = build_wecom_values(
        {"market_intelligence_code": "MI-002061"},
        {"market_intelligence_code": "field_id"},
        {"market_intelligence_code": "text"},
    )
    assert values == {
        "field_id": [{"type": "text", "text": "MI-002061"}]
    }

    relation_values = build_wecom_values(
        {"market_intelligence_record_ids": ["rec1", "rec2"]},
        {"market_intelligence_record_ids": "relation_field"},
        {"market_intelligence_record_ids": "two_way_link_records"},
    )
    assert relation_values["relation_field"] == [
        {"record_id": "rec1"},
        {"record_id": "rec2"},
    ]

    location_values = build_wecom_values(
        {
            "company_name": "Example Pharmacy",
            "company_address": "Houston, TX",
            "company_latitude": 29.7604,
            "company_longitude": -95.3698,
        },
        {"company_location": "location_field"},
        {"company_location": "location"},
    )
    assert location_values["location_field"] == [{
        "latitude": "29.7604",
        "longitude": "-95.3698",
        "source_type": 1,
        "title": "Houston, TX",
    }]

    try:
        build_wecom_values(
            {"market_intelligence_code": "MI-002061"},
            {"market_intelligence_code": None},
            {"market_intelligence_code": "text"},
        )
    except RuntimeError as exc:
        assert "market_intelligence_code" in str(exc)
    else:
        raise AssertionError("Missing WeCom field ID should fail clearly")

    print("market_intelligence_code mapping tests passed")


if __name__ == "__main__":
    main()
