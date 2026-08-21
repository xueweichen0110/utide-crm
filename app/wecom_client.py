import os
import requests
from dotenv import load_dotenv

load_dotenv()


def send_add_record(webhook_url, values):
    payload = {
        "add_records": [
            {
                "values": values
            }
        ]
    }

    response = requests.post(
        webhook_url,
        json=payload,
        headers={"Content-Type": "application/json"},
        timeout=10
    )

    response.raise_for_status()
    result = response.json()

    if result.get("errcode") != 0:
        raise RuntimeError(
            f"WeCom add failed: "
            f"{result.get('errcode')} - {result.get('errmsg')}"
        )

    add_records = result.get("add_records", [])

    if not add_records:
        raise RuntimeError("No add_records returned")

    record_id = add_records[0].get("record_id")

    if not record_id:
        raise RuntimeError("No record_id returned")

    return record_id


def send_update_record(webhook_url, record_id, values):
    payload = {
        "update_records": [
            {
                "record_id": record_id,
                "values": values
            }
        ]
    }

    response = requests.post(
        webhook_url,
        json=payload,
        headers={"Content-Type": "application/json"},
        timeout=10
    )

    response.raise_for_status()
    result = response.json()

    if result.get("errcode") != 0:
        raise RuntimeError(
            f"WeCom update failed: "
            f"{result.get('errcode')} - {result.get('errmsg')}"
        )

    return True