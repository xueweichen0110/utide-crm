import json
import requests

from mcp.server import MCPServer


mcp = MCPServer("utide-crm")

API_URL = "http://127.0.0.1:8000/api/sales-intake"


def normalize_opportunity(payload: dict) -> dict:
    """
    Apply a small deterministic safety rule so that obvious commercial
    signals are not lost if the LLM forgets to set
    should_create_or_update=true.
    """

    activity = payload.get("activity") or {}
    opportunity = payload.get("opportunity") or {}

    product_name = (
        opportunity.get("product_name")
        or activity.get("product_name")
    )

    expected_quantity = (
        opportunity.get("expected_quantity_g")
        or activity.get("demand_quantity_g")
    )

    customer_request = (
        activity.get("customer_request") or ""
    ).lower()

    customer_need = (
        opportunity.get("customer_need") or ""
    ).lower()

    # Explicit commercial signals
    commercial_keywords = [
        "quotation",
        "quote",
        "pricing",
        "price",
        "报价",
        "询价",
        "sample",
        "样品",
        "purchase",
        "采购",
        "sourcing",
        "采购需求",
        "coa",
    ]

    has_commercial_request = any(
        keyword in customer_request
        or keyword in customer_need
        for keyword in commercial_keywords
    )

    has_product_interest = bool(product_name)

    has_quantity_signal = (
        expected_quantity is not None
    )

    should_create = (
        opportunity.get("should_create_or_update") is True
        or (
            has_product_interest
            and (
                has_commercial_request
                or has_quantity_signal
            )
        )
    )

    if should_create:
        opportunity["should_create_or_update"] = True

        if not opportunity.get("product_name"):
            opportunity["product_name"] = product_name

        if (
            opportunity.get("expected_quantity_g") is None
            and expected_quantity is not None
        ):
            opportunity["expected_quantity_g"] = expected_quantity

        if not opportunity.get("stage"):
            opportunity["stage"] = "Qualified"

        if not opportunity.get("customer_need") and product_name:
            opportunity["customer_need"] = (
                f"{product_name} sourcing"
            )

        if not opportunity.get("next_action"):
            opportunity["next_action"] = (
                activity.get("next_action")
            )

    payload["opportunity"] = opportunity

    return payload

@mcp.tool()
def crm_search_customers(
    query: str,
    limit: int = 10,
) -> dict:
    """
    Search existing Utide CRM customers.

    Use this before creating a customer to reduce duplicates.
    """

    session = requests.Session()
    session.trust_env = False

    try:
        response = session.get(
            "http://127.0.0.1:8000/api/customers/search",
            params={
                "q": query,
                "limit": limit,
            },
            timeout=15,
        )

        response.raise_for_status()

        return response.json()

    except requests.RequestException as exc:
        return {
            "status": "error",
            "error_type": "network_error",
            "message": str(exc),
        }
@mcp.tool()
def crm_search_contacts(
    query: str,
    limit: int = 10,
) -> dict:
    """
    Search existing Utide CRM contacts.

    Search by contact name, email, phone, or customer name.
    """

    session = requests.Session()
    session.trust_env = False

    try:
        response = session.get(
            "http://127.0.0.1:8000/api/contacts/search",
            params={
                "q": query,
                "limit": limit,
            },
            timeout=15,
        )

        response.raise_for_status()

        return response.json()

    except requests.RequestException as exc:
        return {
            "status": "error",
            "error_type": "network_error",
            "message": str(exc),
        }
                
@mcp.tool()
def crm_sales_intake(payload_json: str) -> dict:
    """
    Write explicitly confirmed sales CRM data to Utide CRM.

    payload_json must be a JSON string containing:
    customer, contact, activity, opportunity.
    """

    # ---------------------------------------------------------
    # 1. Parse JSON
    # ---------------------------------------------------------

    try:
        payload = json.loads(payload_json)

    except json.JSONDecodeError as exc:
        return {
            "status": "error",
            "error_type": "invalid_json",
            "message": str(exc),
        }

    if not isinstance(payload, dict):
        return {
            "status": "error",
            "error_type": "invalid_payload",
            "message": "Payload must be a JSON object.",
        }

    if "customer" not in payload:
        return {
            "status": "error",
            "error_type": "missing_customer",
            "message": "Missing required object: customer",
        }

    if "activity" not in payload:
        return {
            "status": "error",
            "error_type": "missing_activity",
            "message": "Missing required object: activity",
        }

    # ---------------------------------------------------------
    # 2. Normalize opportunity
    # ---------------------------------------------------------

    payload = normalize_opportunity(payload)

    print(
        "CRM MCP payload:",
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2
        )
    )

    # ---------------------------------------------------------
    # 3. Call FastAPI
    # ---------------------------------------------------------

    session = requests.Session()
    session.trust_env = False

    try:
        response = session.post(
            API_URL,
            json=payload,
            timeout=30
        )

    except requests.RequestException as exc:
        return {
            "status": "error",
            "error_type": "network_error",
            "message": str(exc),
        }

    # ---------------------------------------------------------
    # 4. Preserve FastAPI validation errors
    # ---------------------------------------------------------

    if not response.ok:

        try:
            api_error = response.json()

        except ValueError:
            api_error = {
                "raw_response": response.text
            }

        return {
            "status": "error",
            "error_type": "api_validation_error",
            "http_status": response.status_code,
            "api_error": api_error,
        }

    # ---------------------------------------------------------
    # 5. Success
    # ---------------------------------------------------------

    try:
        return response.json()

    except ValueError:
        return {
            "status": "error",
            "error_type": "invalid_api_response",
            "message": response.text,
        }


if __name__ == "__main__":
    mcp.run()
