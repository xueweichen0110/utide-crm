import os

os.environ.setdefault("LEAD_SCREENING_MODEL", "test-model")

from app.screening.lead_screening_runner import (
    SYSTEM_PROMPT,
    attach_signal_to_existing_screening,
    find_existing_crm_customer,
    insert_screening_result,
    validate_v2_result,
)
from app.mappings.lead_screening_results import (
    LEAD_SCREENING_FIELD_MAP,
    LEAD_SCREENING_FIELD_TYPES,
)


class FakeCursor:
    def __init__(self, crm_customer=None):
        self.execute_calls = []
        self.fetchone_calls = 0
        self.crm_customer = crm_customer

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, query, params=None):
        self.execute_calls.append((query, params))

    def fetchone(self):
        self.fetchone_calls += 1
        responses = [
            self.crm_customer,
            (12,),
            (12, "LS-000012"),
        ]
        return responses[self.fetchone_calls - 1]


class FakeConnection:
    def __init__(self, crm_customer=None):
        self.fake_cursor = FakeCursor(crm_customer)
        self.committed = False

    def cursor(self):
        return self.fake_cursor

    def commit(self):
        self.committed = True


def main():
    assert LEAD_SCREENING_FIELD_MAP["contact_whatsapp"] == "fcCcn1"
    assert LEAD_SCREENING_FIELD_MAP["linkedin_url"] == "f2vwKK"
    assert LEAD_SCREENING_FIELD_TYPES["contact_whatsapp"] == "text"
    assert LEAD_SCREENING_FIELD_TYPES["linkedin_url"] == "url"
    valid = {
        "ai_priority_score": 82,
        "ai_value_potential_score": 76,
        "ai_closed_customer_similarity": "High",
        "ai_high_value_customer_similarity": "Medium",
        "ai_expected_value_band": "Medium",
        "ai_repeat_purchase_potential": "High",
        "ai_channel_value_potential": "High",
        "ai_end_customer_value_potential": "Unknown",
        "ai_attribution_confidence": "Medium",
        "ai_similar_customer_archetype": "Distributor",
        "ai_channel_role": "Distributor",
    }
    assert validate_v2_result(valid) is valid
    assert "Patterns observed among Utide's known closed customers" in SYSTEM_PROMPT
    assert "Darmerica is confirmed" in SYSTEM_PROMPT
    assert "do not use Darmerica as high-value evidence" in SYSTEM_PROMPT
    assert "FINAL\nai_lead_tier is S, A or B" in SYSTEM_PROMPT

    lower_tier = dict(
        valid,
        ai_lead_tier="C",
        ai_outreach_email_subject="Should be removed",
        ai_outreach_email_body="Should be removed",
    )
    validate_v2_result(lower_tier)
    assert lower_tier["ai_outreach_email_subject"] == ""
    assert lower_tier["ai_outreach_email_body"] == ""
    assert "Priority scoring rubric" in SYSTEM_PROMPT
    assert "Hong Kong Utide" in SYSTEM_PROMPT
    assert "香港优肽" in SYSTEM_PROMPT
    assert "Never treat Hong Kong Utide's revenue as evidence" in SYSTEM_PROMPT

    invalid = dict(valid, ai_priority_score=101)
    try:
        validate_v2_result(invalid)
    except ValueError as exc:
        assert "between 0 and 100" in str(exc)
    else:
        raise AssertionError("Out-of-range priority score should fail")

    invalid = dict(valid, ai_channel_role="Customer")
    try:
        validate_v2_result(invalid)
    except ValueError as exc:
        assert "ai_channel_role" in str(exc)
    else:
        raise AssertionError("Unknown channel role should fail")

    complete_result = {
        **valid,
        "ai_customer_type": "Distributor",
        "ai_qualification": "Qualified",
        "ai_exact_product_match": ["Tirzepatide"],
        "ai_related_opportunity": [],
        "ai_external_sourcing": "Strong",
        "ai_demand_evidence": "Evidence",
        "ai_contactability": "Strong",
        "ai_commercial_fit": "Strong",
        "ai_lead_tier": "A",
        "ai_confidence": "High",
        "ai_similarity_reasons": "Similar channel profile",
        "ai_value_reasons": "Strong repeat channel potential",
        "ai_recommended_outreach_angle": "Discuss repeat supply",
        "ai_primary_reason": "Commercial fit",
        "ai_information_gaps": "None",
        "ai_evidence": "Source evidence",
        "contact_name": "Jane Doe",
        "contact_email": "jane@example.com",
        "contact_phone": "+1 555 0100",
        "contact_whatsapp": "+1 555 0100",
        "linkedin_url": "https://www.linkedin.com/in/jane-doe",
        "company_website": "https://example.com",
        "company_address": "Houston, TX",
        "ai_outreach_email_subject": "Peptide supply discussion",
        "ai_outreach_email_body": "Hello Jane, ...",
        "crm_relationship": "Unknown",
    }
    signal = {
        "market_intelligence_code": "MI-000001",
        "company_name": "Example Company",
        "signal_source": "test",
        "id": 1,
    }
    connection = FakeConnection()
    row = insert_screening_result(connection, signal, complete_result)
    insert_query, insert_params = connection.fake_cursor.execute_calls[2]
    assert insert_query.count("%s") == len(insert_params)
    assert insert_params[-2:] == ("Unknown", None)
    assert row == (12, "LS-000012")
    assert connection.committed is True

    connection = FakeConnection((9, "Example Company", "wecom123"))
    assert find_existing_crm_customer(connection, "Example Company") == (
        9,
        "Example Company",
        "wecom123",
    )

    class SourceCursor(FakeCursor):
        def fetchone(self):
            return (7, "LS-000007", "APC")

    connection = FakeConnection()
    connection.fake_cursor = SourceCursor()
    attached = attach_signal_to_existing_screening(
        connection,
        {
            "company_name": "Example Company",
            "signal_source": "clinicaltrials.gov",
        },
    )
    assert attached == (7, "LS-000007")
    update_params = connection.fake_cursor.execute_calls[1][1]
    assert update_params == ("APC; clinicaltrials.gov", 7)

    print("lead screening V3 tests passed")


if __name__ == "__main__":
    main()
