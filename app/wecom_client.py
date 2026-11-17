import os
import threading
import time
import requests
from dotenv import load_dotenv
import json

# load_dotenv()

WECOM_REQUEST_TIMEOUT_SECONDS = float(
    os.getenv("WECOM_REQUEST_TIMEOUT_SECONDS", "30")
)
WECOM_API_BASE_URL = "https://qyapi.weixin.qq.com/cgi-bin"

_SMARTSHEET_KEY_TYPE_FIELD_TITLE = "CELL_VALUE_KEY_TYPE_FIELD_TITLE"
_SMARTSHEET_KEY_TYPE_FIELD_ID = "CELL_VALUE_KEY_TYPE_FIELD_ID"

_token_cache = {}
_token_cache_lock = threading.Lock()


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
    cache_key = (corp_id, corp_secret)
    now = time.monotonic()
    with _token_cache_lock:
        entry = _token_cache.get(cache_key)
        if entry and entry["expires_at"] > now:
            return entry["token"]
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
    token = result["access_token"]
    ttl = float(result.get("expires_in") or 7200)
    with _token_cache_lock:
        _token_cache[cache_key] = {
            "token": token,
            "expires_at": now + max(60.0, ttl - 300.0),
        }
    return token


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


class WeComAPIError(RuntimeError):
    """SmartSheet API failure; message carries only the operation and errcode."""

    def __init__(self, operation, errcode):
        super().__init__(f"WeCom {operation} failed: errcode={errcode}")
        self.operation = operation
        self.errcode = errcode


class WeComReadError(RuntimeError):
    """Safe API diagnostic that never contains request URLs or credentials."""


def _safe_errcode(result):
    code = result.get("errcode")
    return code if isinstance(code, int) else "unknown"


def _cell_value(value):
    """Normalize a Python value into a SmartSheet cell payload.

    str is written as a text cell (the API expects an array of CellTextValue);
    lists/dicts are assumed to be pre-shaped cell payloads (select, url,
    user, image fields) and pass through unchanged; numbers and bools are
    written raw for number/checkbox fields.
    """
    if isinstance(value, str):
        return [{"type": "text", "text": value}]
    if isinstance(value, (list, dict, bool, int, float)):
        return value
    raise ValueError(f"Unsupported smartsheet cell value type: {type(value).__name__}")


def _smartsheet_post(operation, path, *, corp_id, corp_secret, payload):
    token = _get_access_token(corp_id, corp_secret)
    response = requests.post(
        f"{WECOM_API_BASE_URL}{path}",
        params={"access_token": token},
        json=payload,
        headers={"Content-Type": "application/json"},
        timeout=WECOM_REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    result = response.json()
    if result.get("errcode") != 0:
        raise WeComAPIError(operation, _safe_errcode(result))
    return result


def list_smartsheet_sheets(*, corp_id, corp_secret, doc_id):
    """List sub-sheets of a smartsheet doc; each item has sheet_id/title/type."""
    result = _smartsheet_post(
        "get_sheet", "/wedoc/smartsheet/get_sheet",
        corp_id=corp_id, corp_secret=corp_secret, payload={"docid": doc_id})
    return result.get("sheet_list", [])


def list_smartsheet_fields(*, corp_id, corp_secret, doc_id, sheet_id):
    """Return field definitions (field_id, field_title, field_type) for a sub-sheet."""
    result = _smartsheet_post(
        "get_fields", "/wedoc/smartsheet/get_fields",
        corp_id=corp_id, corp_secret=corp_secret,
        payload={"docid": doc_id, "sheet_id": sheet_id})
    return result.get("fields", [])


def add_smartsheet_records(*, corp_id, corp_secret, doc_id, sheet_id, records,
                           key_type=_SMARTSHEET_KEY_TYPE_FIELD_TITLE):
    """Add up to 500 records via the open API.

    `records` is a list of dicts keyed by field title (default) or field id;
    values go through `_cell_value`. Returns the API echo list
    (record_id + values); raises WeComAPIError when the write outcome is known
    to have failed.
    """
    if not records or len(records) > 500:
        raise ValueError("records must contain between 1 and 500 rows")
    payload = {
        "docid": doc_id,
        "sheet_id": sheet_id,
        "key_type": key_type,
        "records": [
            {"values": {key: _cell_value(value) for key, value in row.items()}}
            for row in records
        ],
    }
    result = _smartsheet_post(
        "add_records", "/wedoc/smartsheet/add_records",
        corp_id=corp_id, corp_secret=corp_secret, payload=payload)
    created = result.get("records", [])
    if not created or not created[0].get("record_id"):
        raise WeComAPIError("add_records", "no_record_id_returned")
    return created


def add_smartsheet_record(*, corp_id, corp_secret, doc_id, sheet_id, values,
                          key_type=_SMARTSHEET_KEY_TYPE_FIELD_TITLE):
    """Add a single record; returns its record_id."""
    created = add_smartsheet_records(
        corp_id=corp_id, corp_secret=corp_secret,
        doc_id=doc_id, sheet_id=sheet_id,
        records=[values], key_type=key_type)
    return created[0]["record_id"]


def update_smartsheet_records(*, corp_id, corp_secret, doc_id, sheet_id,
                              updates, key_type=_SMARTSHEET_KEY_TYPE_FIELD_TITLE):
    """Update up to 500 records; `updates` is [{record_id, values}, ...]."""
    if not updates or len(updates) > 500:
        raise ValueError("updates must contain between 1 and 500 rows")
    payload = {
        "docid": doc_id,
        "sheet_id": sheet_id,
        "key_type": key_type,
        "records": [
            {
                "record_id": item["record_id"],
                "values": {
                    key: _cell_value(value) for key, value in item["values"].items()
                },
            }
            for item in updates
        ],
    }
    result = _smartsheet_post(
        "update_records", "/wedoc/smartsheet/update_records",
        corp_id=corp_id, corp_secret=corp_secret, payload=payload)
    return result.get("records", [])


def update_smartsheet_record(*, corp_id, corp_secret, doc_id, sheet_id,
                             record_id, values,
                             key_type=_SMARTSHEET_KEY_TYPE_FIELD_TITLE):
    """Update one record by record_id; returns the API echo list."""
    if not record_id:
        raise ValueError("record_id is required")
    return update_smartsheet_records(
        corp_id=corp_id, corp_secret=corp_secret,
        doc_id=doc_id, sheet_id=sheet_id,
        updates=[{"record_id": record_id, "values": values}],
        key_type=key_type)


def delete_smartsheet_records(*, corp_id, corp_secret, doc_id, sheet_id,
                              record_ids):
    """Delete records by id. Irreversible — keep out of agent-exposed tools."""
    if not record_ids or len(record_ids) > 500:
        raise ValueError("record_ids must contain between 1 and 500 ids")
    result = _smartsheet_post(
        "delete_records", "/wedoc/smartsheet/delete_records",
        corp_id=corp_id, corp_secret=corp_secret,
        payload={
            "docid": doc_id,
            "sheet_id": sheet_id,
            "records": [{"record_id": r} for r in record_ids],
        })
    return result


def query_smartsheet_records(*, corp_id, corp_secret, doc_id, sheet_id,
                             view_id=None, field_id=None, expected_value=None,
                             max_rows=2000):
    """Read records with optional view filter; exact text match on field_id if given.

    Returns [{record_id, values}] with raw values; empty list when nothing matches.
    Raises WeComAPIError on any API failure — never silently reports a partial
    or failed read as empty.
    """
    token = _get_access_token(corp_id, corp_secret)
    cursor = None
    matched, scanned = [], 0

    while True:
        payload = {"docid": doc_id, "sheet_id": sheet_id}
        if view_id:
            payload["view_id"] = view_id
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
            raise WeComAPIError("get_records", _safe_errcode(result))
        for record in result.get("records", []):
            scanned += 1
            values = record.get("values") or {}
            if field_id is not None:
                if _plain_text_cell_value(values.get(field_id)) != expected_value:
                    continue
            record_id = record.get("record_id")
            if record_id:
                matched.append({"record_id": record_id, "values": values})
        if scanned >= max_rows:
            raise WeComAPIError("get_records", "max_rows_exceeded")
        if not result.get("has_more"):
            return matched
        cursor = result.get("next_cursor") or result.get("cursor")
        if not cursor:
            raise WeComAPIError("get_records", "has_more_without_cursor")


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


if __name__ == '__main__':
    from pathlib import Path
    from dotenv import dotenv_values

    # 明确读取项目根目录的配置文件，不启动任何业务服务。
    env_path = Path(__file__).resolve().parent.parent / ".env.mail-test"
    if not env_path.exists():
        raise SystemExit(f"找不到配置文件：{env_path}")
    config = dotenv_values(str(env_path))
    required = (
        "WECOM_CORP_ID",
        "WECOM_SMARTSHEET_CORP_SECRET",
        "WECOM_TEST_DOC_ID",
        "WECOM_TEST_SHEET_ID",
    )
    missing = [key for key in required if not config.get(key)]
    if missing:
        raise SystemExit("缺少配置：" + ", ".join(missing))

    base = "https://qyapi.weixin.qq.com/cgi-bin"
    stage = "获取令牌"

    try:
        response = requests.get(
            base + "/gettoken",
            params={
                "corpid": config["WECOM_CORP_ID"],
                "corpsecret": config["WECOM_SMARTSHEET_CORP_SECRET"],
            },
            timeout=20,
        )
        response.raise_for_status()
        result = response.json()

        if result.get("errcode") != 0:
            raise SystemExit(f"获取令牌失败，errcode={result.get('errcode')}")
        token = result.get("access_token")
        if not token:
            raise SystemExit("响应中没有访问令牌")
        print("获取令牌：成功")

        # 只请求第一页，不继续翻页，不打印记录内容。
        stage = "读取记录"
        response = requests.post(
            base + "/wedoc/smartsheet/get_records",
            params={"access_token": token},
            json={
                "docid": config["WECOM_TEST_DOC_ID"],
                "sheet_id": config["WECOM_TEST_SHEET_ID"],
            },
            timeout=20,
        )
        response.raise_for_status()
        result = response.json()

        if result.get("errcode") != 0:
            raise SystemExit(f"读取记录失败，errcode={result.get('errcode')}")
        records = result.get("records")
        if not isinstance(records, list):
            raise SystemExit("响应缺少有效的 records 列表")

        print(f"读取记录：成功，本页 {len(records)} 条")
        print(f"是否还有下一页：{result.get('has_more', '未返回')}")
    except requests.RequestException as exc:
        raise SystemExit(f"{stage}网络请求失败：{type(exc).__name__}")
    except ValueError:
        raise SystemExit(f"{stage}返回的内容不是有效 JSON")