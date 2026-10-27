"""Read-only WeCom CLI adapter. Remote context strings are never executed or forwarded."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
import threading
from contextlib import contextmanager
from pathlib import Path


class CliReadError(RuntimeError):
    """Only safe numeric error codes / local diagnostics, never raw CLI output."""


class CliRateLimitError(CliReadError):
    """Remote quota or a persisted local cooldown; do not retry this batch."""


_call_lock = threading.Lock()
_last_call = 0.0
_budget = threading.local()


class CliBudgetError(CliRateLimitError):
    """Local protective request budget, not a claim about the platform's quota."""


@contextmanager
def request_budget(limit):
    previous = getattr(_budget, 'remaining', None)
    previous_counter = getattr(_budget, 'counter', None)
    counter = {'used': 0, 'limit': limit}
    _budget.remaining = limit
    _budget.counter = counter
    try:
        yield counter
    finally:
        _budget.remaining = previous
        _budget.counter = previous_counter


def reserve_requests(count):
    remaining = getattr(_budget, 'remaining', None)
    if remaining is not None and remaining < count:
        raise CliBudgetError('Local CLI request budget reached; checkpoint retained')


def _state_path():
    return Path(os.getenv('WECOM_CLI_STATE_FILE', str(Path(__file__).resolve().parents[2] / 'logs' / 'cli-cooldown.json')))


def check_cooldown():
    path = _state_path()
    if path.exists():
        try:
            until = float(json.loads(path.read_text(encoding='utf-8'))['until'])
        except (ValueError, KeyError, TypeError):
            raise CliReadError('Invalid CLI cooldown state; inspect local state file') from None
        if until > time.time():
            raise CliRateLimitError(f'CLI cooldown active; retry after {int(until - time.time()) + 1} seconds')


def _start_cooldown():
    seconds = max(60, int(os.getenv('WECOM_CLI_COOLDOWN_SECONDS', '3600')))
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f'.{os.getpid()}.tmp')
    temporary.write_text(json.dumps({'until': time.time() + seconds, 'errcode': 850005}), encoding='utf-8')
    temporary.replace(path)


def call(arguments):
    global _last_call
    check_cooldown()
    reserve_requests(1)
    with _call_lock:
        interval = float(os.getenv('WECOM_CLI_MIN_INTERVAL_SECONDS', '2'))
        if not 0 <= interval <= 60:
            raise CliReadError('WECOM_CLI_MIN_INTERVAL_SECONDS must be between 0 and 60')
        delay = interval - (time.monotonic() - _last_call)
        if delay > 0:
            time.sleep(delay)
        _last_call = time.monotonic()
    if getattr(_budget, 'remaining', None) is not None:
        _budget.remaining -= 1
        _budget.counter['used'] += 1
    try:
        result = subprocess.run([os.getenv('WECOM_CLI_BIN', 'wecom-cli'), *arguments],
                                capture_output=True, text=True, encoding='utf-8',
                                timeout=int(os.getenv('WECOM_CLI_TIMEOUT_SECONDS', '90')),
                                check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CliReadError(f'CLI unavailable: {type(exc).__name__}') from None
    try:
        payload = json.loads(result.stdout)
    except (ValueError, TypeError):
        raise CliReadError('CLI returned invalid JSON; response not treated as an empty result') from None
    if not isinstance(payload, dict):
        raise CliReadError('CLI returned a non-object response')
    error = payload.get('error')
    code = error.get('code') if isinstance(error, dict) else payload.get('errcode')
    if result.returncode or code != 0:
        if code == 850005:
            _start_cooldown()
            raise CliRateLimitError('CLI rate limited: errcode=850005; batch stopped and cooldown saved')
        safe = code if isinstance(code, int) else 'unknown'
        raise CliReadError(f'CLI read failed: errcode={safe}')
    return payload


def parse_rows(payload):
    if payload.get('errcode') != 0:
        code = payload.get('errcode')
        raise CliReadError(f'CLI query failed: errcode={code if isinstance(code, int) else "unknown"}')
    values = payload.get('values')
    if not isinstance(values, list) or len(values) != 1 or payload.get('has_more'):
        raise CliReadError('CLI query missing complete single-query values')
    value = values[0]
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            raise CliReadError('CLI row payload is not valid JSON') from None
    if not isinstance(value, dict) or not isinstance(value.get('rows'), list) or value.get('has_more'):
        raise CliReadError('CLI rows missing or truncated; not an empty result')
    rows = value['rows']
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('RECORD_ID'), str) or not row['RECORD_ID']:
            raise CliReadError('CLI query returned an invalid record identity')
    if len({r['RECORD_ID'] for r in rows}) != len(rows):
        raise CliReadError('CLI query returned duplicate record identities')
    return rows


def identifier(value):
    if not isinstance(value, str) or not value or any(c in value for c in ('`', '\n', '\r', '\x00')):
        raise ValueError('Invalid CLI table/field identifier')
    return '`' + value + '`'


def literal(value):
    # Business codes and record IDs are generated identifiers, not arbitrary SQL expressions.
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', value):
        raise ValueError('Invalid business code or record ID')
    return '"' + value + '"'


def query(doc_id, statement):
    return parse_rows(call(['smartsheet', 'records', 'query', '--docid', doc_id, '--sql', statement]))


def read_batch(config, record_ids, codes, field_ids):
    """Two bounded SQL filters also find foreign rows sharing a business code."""
    if len(record_ids) > 100 or len(codes) > 100:
        raise CliReadError('CLI batch exceeds 100 rows')
    columns = [c for c, fid in config.fields.items() if fid in field_ids]
    conditions = []
    if record_ids:
        conditions.append('RECORD_ID IN (' + ', '.join(literal(x) for x in record_ids) + ')')
    if codes:
        from app.intelligence.crm_sync import TABLES
        title = identifier(config.titles[TABLES[config.table]])
        conditions.append(title + ' IN (' + ', '.join(literal(x) for x in codes) + ')')
    if not conditions:
        return []
    select = ', '.join(['RECORD_ID'] + [identifier(config.titles[c]) for c in columns])
    rows = query(config.lookup['doc_id'], f'SELECT {select} FROM {identifier(config.sheet_title)} '
                 + 'WHERE (' + ' OR '.join(conditions) + ') LIMIT 1000')
    if len(rows) >= 1000:
        raise CliReadError('CLI batch saturated; completeness not confirmed')
    if any(config.titles[c] not in r for r in rows for c in columns):
        raise CliReadError('CLI batch omitted requested fields')
    return [{'record_id': r['RECORD_ID'], 'values': {
        config.fields[c]: r[config.titles[c]] for c in columns}} for r in rows]


def validate_fields(config):
    data = call(['smartsheet', 'fields', 'list', '--json', json.dumps(
        {'docid': config.lookup['doc_id'], 'sheet_title': config.sheet_title, 'limit': 100}, ensure_ascii=False)])
    fields = data.get('fields')
    if not isinstance(fields, list) or data.get('has_more') or data.get('total', len(fields)) != len(fields):
        raise CliReadError('CLI field list missing or incomplete')
    by_id = {f.get('field_id'): f for f in fields if isinstance(f, dict)}
    for column, field_id in config.fields.items():
        field = by_id.get(field_id)
        if field is None or field.get('field_title') != config.titles[column] or field.get('field_type') != config.types[column]:
            raise CliReadError(f'CRM field name/type mismatch: {config.table}.{column}')
    return True


def find_matches(config, code):
    from app.intelligence.crm_sync import TABLES
    title = config.titles[TABLES[config.table]]
    rows = query(config.lookup['doc_id'], f'SELECT RECORD_ID FROM {identifier(config.sheet_title)} '
                 f'WHERE {identifier(title)} = {literal(code)} LIMIT 2')
    return [row['RECORD_ID'] for row in rows]


def read_records(config, *, record_id=None, field_ids=None):
    columns = [c for c, field in config.fields.items() if field_ids is None or field in field_ids]
    if record_id:
        select = ', '.join(['RECORD_ID'] + [identifier(config.titles[c]) for c in columns])
        rows = query(config.lookup['doc_id'], f'SELECT {select} FROM {identifier(config.sheet_title)} '
                     f'WHERE RECORD_ID = {literal(record_id)} LIMIT 2')
        if len(rows) > 1 or any(row['RECORD_ID'] != record_id for row in rows):
            raise CliReadError('CLI record identity filter did not match the requested row')
        for row in rows:
            if any(config.titles[c] not in row for c in columns):
                raise CliReadError('CLI query omitted requested fields')
            yield {'record_id': row['RECORD_ID'],
                   'values': {config.fields[c]: row[config.titles[c]] for c in columns}}
        return

    # RECORD_ID inequality and ORDER BY use inconsistent collation on the live service.
    # For full scans use the documented opaque cursor, never lexical comparisons.
    maximum = int(os.getenv('WECOM_CLI_SCAN_MAX_ROWS', '50000'))
    limit = min(500, 9999 // max(1, len(columns)))
    cursor = None
    expected_total = None
    seen_cursors, seen_ids = set(), set()
    while True:
        request = {'docid': config.lookup['doc_id'], 'sheet_title': config.sheet_title,
                   'field_titles': [config.titles[c] for c in columns], 'limit': limit}
        if cursor is not None:
            request['cursor'] = cursor
        data = call(['smartsheet', 'records', 'list', '--json', json.dumps(request, ensure_ascii=False)])
        reported_total = data.get('total')
        if reported_total is not None:
            if type(reported_total) is not int or reported_total < 0:
                raise CliReadError('CLI cursor total is invalid')
            if expected_total is not None and expected_total != reported_total:
                raise CliReadError('CLI cursor total changed during scan; retry when table is stable')
            expected_total = reported_total
            if expected_total > maximum:
                raise CliReadError('CLI scan total exceeds ceiling; completeness not confirmed')
        records = data.get('records')
        if records is None and data.get('total') == 0 and not data.get('has_more') and not data.get('next_cursor'):
            records = []
        if not isinstance(records, list):
            raise CliReadError('CLI cursor records missing; completeness not confirmed')
        for record in records:
            if not isinstance(record, dict):
                raise CliReadError('CLI cursor record invalid')
            identity = record.get('record_id')
            if not isinstance(identity, str) or not identity:
                raise CliReadError('CLI cursor record identity missing')
            if identity in seen_ids:
                raise CliReadError('Duplicate CRM record across cursor pages; completeness not confirmed')
            seen_ids.add(identity)
            if len(seen_ids) > maximum:
                raise CliReadError('CLI scan ceiling reached; completeness not confirmed')
            values = record.get('values', record.get('fields'))
            if not isinstance(values, dict):
                raise CliReadError('CLI cursor field values missing')
            # The official list API uses sparse cells: absent requested cells are empty.
            # Field identity/name/type was validated separately before synchronization.
            yield {'record_id': identity, 'values': {
                config.fields[c]: values.get(config.titles[c], values.get(config.fields[c])) for c in columns}}
        more = data.get('has_more')
        next_cursor = data.get('next_cursor')
        if more is not None and not isinstance(more, bool):
            raise CliReadError('CLI cursor has_more must be a boolean')
        if more is False and next_cursor:
            raise CliReadError('CLI cursor returned conflicting end-of-page metadata')
        if more is True or next_cursor:
            if not isinstance(next_cursor, str) or not next_cursor or not records or next_cursor in seen_cursors:
                raise CliReadError('CLI next cursor missing or did not advance; completeness not confirmed')
            seen_cursors.add(next_cursor)
            cursor = next_cursor
            continue
        if more is False or 'next_cursor' in data or data.get('total') == len(seen_ids):
            if expected_total is not None and expected_total != len(seen_ids):
                raise CliReadError('CLI cursor total disagrees with received records; completeness not confirmed')
            return
        raise CliReadError('CLI cursor termination metadata missing; completeness not confirmed')
