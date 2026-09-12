import os
import requests
from dotenv import load_dotenv
import json

load_dotenv()

WECOM_REQUEST_TIMEOUT_SECONDS = float(
    os.getenv("WECOM_REQUEST_TIMEOUT_SECONDS", "30")
)
WECOM_API_BASE_URL = "https://qyapi.weixin.qq.com/cgi-bin"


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
        timeout=WECOM_REQUEST_TIMEOUT_SECONDS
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
        timeout=WECOM_REQUEST_TIMEOUT_SECONDS
    )

    response.raise_for_status()
    result = response.json()

    if result.get("errcode") != 0:
        raise RuntimeError(
            f"WeCom update failed: "
            f"{result.get('errcode')} - {result.get('errmsg')}"
        )

    return True


def _get_access_token(corp_id, corp_secret):
    response = requests.get(
        f"{WECOM_API_BASE_URL}/gettoken",
        params={"corpid": corp_id, "corpsecret": corp_secret},
        timeout=WECOM_REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    result = response.json()
    if result.get("errcode") != 0 or not result.get("access_token"):
        raise RuntimeError(
            "WeCom access token failed: "
            f"{result.get('errcode')} - {result.get('errmsg')}"
        )
    return result["access_token"]


def _plain_text_cell_value(value):
    """Return comparable text from a WeCom SmartSheet text cell."""
    if isinstance(value, str):
        return value.strip()
    if not isinstance(value, list):
        return ""
    return "".join(
        str(item.get("text", ""))
        for item in value
        if isinstance(item, dict)
    ).strip()


def find_smartsheet_records_by_text_field(
    *, corp_id, corp_secret, doc_id, sheet_id, field_id, expected_value
):
    """Return record IDs whose text field exactly matches expected_value."""
    token = _get_access_token(corp_id, corp_secret)
    cursor = None
    matches = []

    while True:
        payload = {"docid": doc_id, "sheet_id": sheet_id}
        if cursor:
            payload["cursor"] = cursor
        response = requests.post(
            f"{WECOM_API_BASE_URL}/wedoc/smartsheet/get_records",
            params={"access_token": token},
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=WECOM_REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        result = response.json()
        if result.get("errcode") != 0:
            raise RuntimeError(
                "WeCom record query failed: "
                f"{result.get('errcode')} - {result.get('errmsg')}"
            )
        for record in result.get("records", []):
            values = record.get("values") or {}
            if _plain_text_cell_value(values.get(field_id)) == expected_value:
                record_id = record.get("record_id")
                if record_id:
                    matches.append(record_id)
        if not result.get("has_more"):
            return matches
        cursor = result.get("next_cursor") or result.get("cursor")
        if not cursor:
            raise RuntimeError("WeCom record query returned has_more without cursor")


class WeComReadError(RuntimeError):
    """Safe API diagnostic that never contains request URLs or credentials."""


def list_smartsheet_records(*, corp_id, corp_secret, doc_id, sheet_id):
    """Read all pages; never treat an API failure as an empty company list."""
    token = _get_access_token(corp_id, corp_secret)
    records, seen = [], set()
    cursor = None
    while True:
        payload = {'docid': doc_id, 'sheet_id': sheet_id}
        if cursor:
            payload['cursor'] = cursor
        response = requests.post(
            f'{WECOM_API_BASE_URL}/wedoc/smartsheet/get_records',
            params={'access_token': token}, json=payload,
            timeout=WECOM_REQUEST_TIMEOUT_SECONDS)
        response.raise_for_status()
        result = response.json()
        if result.get('errcode') != 0:
            code = result.get('errcode')
            safe_code = code if isinstance(code, int) else 'unknown'
            raise WeComReadError(f'WeCom get_records failed: errcode={safe_code}')
        if not isinstance(result.get('records'), list):
            raise WeComReadError('WeCom record query returned invalid records')
        records.extend(result['records'])
        if not result.get('has_more'):
            if any(not r.get('record_id') or not isinstance(r.get('values'), dict) for r in records):
                raise RuntimeError('Invalid sheet record')
            return list({r['record_id']: r for r in records}.values())
        cursor = result.get('next_cursor') or result.get('cursor')
        if not cursor or cursor in seen:
            raise RuntimeError('Invalid WeCom pagination cursor')
        seen.add(cursor)
