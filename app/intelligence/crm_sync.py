"""CRM synchronization for the two market-intelligence tables only."""
from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from psycopg.rows import dict_row

from app.mappings.lead_signals import LEAD_SIGNAL_FIELD_MAP, LEAD_SIGNAL_FIELD_TYPES
from app.mappings.intelligence_runs import INTELLIGENCE_RUN_FIELD_MAP, INTELLIGENCE_RUN_FIELD_TYPES
from app.wecom_client import (
    list_smartsheet_records, _plain_text_cell_value, send_add_record, send_update_record,
)

LOG = logging.getLogger(__name__)
TABLES = {'lead_signals': 'market_intelligence_code', 'intelligence_runs': 'run_code'}
# 只向 CRM 同步市场情报主表；运行记录表留在 PostgreSQL，避免额外写表。
SYNC_TABLES = ('lead_signals',)
HUMAN_FIELDS = {'customer_fit_score', 'is_new', 'is_reviewed', 'is_customer_candidate'}


class RowSyncError(ValueError):
    """A specific source row needs reconciliation; do not fan out CLI retries."""
    def __init__(self, row_id, message):
        self.row_id = row_id
        super().__init__(message)


@dataclass(frozen=True)
class Config:
    table: str
    webhook: str
    lookup: dict
    fields: dict
    types: dict
    provider: str = 'openapi'
    sheet_title: str = ''
    titles: dict = field(default_factory=dict)


def load_configs():
    provider = os.getenv('WECOM_READ_PROVIDER', 'openapi')
    if provider not in ('openapi', 'cli'):
        raise ValueError('WECOM_READ_PROVIDER must be cli or openapi')
    overrides = {}
    path = os.getenv('WECOM_FIELD_MAP_FILE')
    if path:
        overrides = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        if set(overrides) - set(TABLES):
            raise ValueError('Field mapping supports only the two intelligence tables')
    configs = []
    for table, source_map, types in (
        ('lead_signals', LEAD_SIGNAL_FIELD_MAP, LEAD_SIGNAL_FIELD_TYPES),
        ('intelligence_runs', INTELLIGENCE_RUN_FIELD_MAP, INTELLIGENCE_RUN_FIELD_TYPES),
    ):
        if table not in SYNC_TABLES:
            continue
        prefix = 'WECOM_' + table.upper()
        fields = {key: value for key, value in source_map.items() if key not in HUMAN_FIELDS}
        types = dict(types)
        titles = {}
        code = TABLES[table]
        if table == 'intelligence_runs':
            fields[code] = os.getenv('WECOM_INTELLIGENCE_RUNS_CODE_FIELD_ID')
            types[code] = 'text'
        if table in overrides:
            # Full mapping replaces defaults, allowing a different CRM document.
            fields, types = {}, {}
            for key, item in overrides[table].items():
                if key not in set(source_map) | {code} or key in HUMAN_FIELDS:
                    raise ValueError(f'Unsupported mapped column: {table}.{key}')
                fields[key], types[key] = item['id'], item['type']
                titles[key] = item.get('title', '')
        if not fields.get(code) or any(not isinstance(v, str) or not v.strip() or v.startswith('REQUIRED_') for v in fields.values()):
            raise ValueError(f'Missing CRM field IDs for {table}')
        if len(set(fields.values())) != len(fields):
            raise ValueError(f'Duplicate CRM field IDs for {table}')
        if types.get(code) != 'text':
            raise ValueError(f'{table} business code must map to a text field')
        lookup = dict(corp_id=os.getenv('WECOM_CORP_ID'),
                      corp_secret=os.getenv('WECOM_SMARTSHEET_CORP_SECRET'),
                      doc_id=os.getenv(prefix + '_DOC_ID'),
                      sheet_id=os.getenv(prefix + '_SHEET_ID'))
        webhook = os.getenv(prefix + '_WEBHOOK_URL')
        required = lookup.values() if provider == 'openapi' else (lookup['doc_id'], lookup['sheet_id'])
        if not webhook or not webhook.startswith('https://') or not all(required):
            raise ValueError(f'Missing CRM credentials/document configuration for {table}')
        sheet_title = os.getenv(prefix + '_SHEET_TITLE', '市场情报' if table == 'lead_signals' else '市场情报运行记录')
        if provider == 'cli' and (set(titles) != set(fields) or not all(titles.values())):
            raise ValueError(f'CLI mappings require title for every field: {table}')
        configs.append(Config(table, webhook, lookup, fields, types, provider, sheet_title, titles))
    return configs


def build_values(record, fields, types, *, clear_empty=False):
    values = {}
    for column, field in fields.items():
        value = record.get(column)
        if value is None or value == '':
            if clear_empty and column in record:
                values[field] = [] if types[column] in ('text', 'single_select', 'url') else None
            continue
        kind = types[column]
        if kind == 'text':
            values[field] = [{'type': 'text', 'text': str(value)}]
        elif kind == 'single_select':
            values[field] = [{'text': str(value)}]
        elif kind == 'number':
            values[field] = float(value)
        elif kind == 'checkbox':
            values[field] = value if isinstance(value, bool) else str(value).lower() in ('true', '1', 'yes')
        elif kind == 'url':
            if not str(value).startswith(('https://', 'http://')):
                raise ValueError(f'Invalid source URL: {column}')
            values[field] = [{'type': 'url', 'text': str(value), 'link': str(value)}]
        elif kind == 'date_time':
            if not isinstance(value, datetime) or value.tzinfo is None:
                raise ValueError(f'Timestamp must include timezone: {column}')
            values[field] = str(int(value.timestamp() * 1000))
        else:
            raise ValueError(f'Unsupported CRM field type: {kind}')
    return values


def verify_cleared(config, record_id, values):
    cleared = {field for field, value in values.items() if value is None or value == []}
    if not cleared:
        return
    remote = next((row for row in remote_records(config, record_id=record_id, field_ids=cleared)
                   if row['record_id'] == record_id), None)
    if remote is None:
        raise RuntimeError('Cannot verify field clear: remote record missing')
    for field in cleared:
        value = remote['values'].get(field)
        if config.provider == 'cli' and value is False and next((config.types[c] for c, f in config.fields.items() if f == field), None) == 'checkbox':
            continue
        if value not in (None, '', []):
            raise RuntimeError('CRM field clear not yet visible; synchronization not confirmed')


def choose_record(matches, *, attempted):
    matches = list(set(matches))
    if len(matches) > 1:
        raise RuntimeError('Duplicate CRM business code; creation blocked')
    if matches:
        return matches[0]
    if attempted:
        raise RuntimeError('Creation outcome unknown; reconcile before retry-create')
    return None


def lookup_matches(config, code):
    if config.provider == 'cli':
        from app.intelligence.cli_reader import find_matches
        return find_matches(config, code)
    # ponytail: full-sheet scan per unlinked row; use a verified filtered API if volume requires it.
    records = list_smartsheet_records(**config.lookup)
    field = config.fields[TABLES[config.table]]
    return [r['record_id'] for r in records
            if _plain_text_cell_value(r['values'].get(field)) == code]


def remote_records(config, *, record_id=None, field_ids=None):
    if config.provider == 'cli':
        from app.intelligence.cli_reader import read_records
        return read_records(config, record_id=record_id, field_ids=field_ids)
    return list_smartsheet_records(**config.lookup)


def _version(table, row):
    return row['updated_at'] if table == 'lead_signals' else (row['run_finished_at'], row['run_status'])


def sync_linked_batch(conn, config, row_ids):
    """Update linked CLI rows using one preflight and one shared readback query."""
    from app.intelligence.cli_reader import read_batch
    if config.provider != 'cli' or config.table not in TABLES or len(row_ids) > 100:
        raise ValueError('Linked batch requires CLI, supported table and at most 100 rows')
    result = dict(synced=0, pending=0, skipped=0, failed=0)
    if not row_ids:
        return result
    table, code_column = config.table, TABLES[config.table]
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(f'SELECT * FROM {table} WHERE id = ANY(%s) ORDER BY id FOR UPDATE', (row_ids,))
        rows = cur.fetchall()
        missing = set(row_ids) - {r['id'] for r in rows}
        if missing:
            raise RowSyncError(min(missing), 'Batch source row missing')
        for row in rows:
            if not row['wecom_record_id'] or not row[code_column]:
                raise RowSyncError(row['id'], 'Linked batch cannot create remote rows')
        if table == 'intelligence_runs' and any(r['run_status'] not in ('success', 'failed') for r in rows):
            raise ValueError('Batch contains nonterminal run')
        ids = [r['wecom_record_id'] for r in rows]
        codes = [r[code_column] for r in rows]
        seen_ids, seen_codes = set(), set()
        for row in rows:
            if row['wecom_record_id'] in seen_ids or row[code_column] in seen_codes:
                raise RowSyncError(row['id'], 'Duplicate batch links or business codes')
            seen_ids.add(row['wecom_record_id'])
            seen_codes.add(row[code_column])
        cur.execute(f'SELECT wecom_record_id FROM {table} WHERE wecom_record_id = ANY(%s) '
                    'GROUP BY wecom_record_id HAVING count(*) > 1', (ids,))
        duplicate_links = {r['wecom_record_id'] for r in cur.fetchall()}
        for row in rows:
            if row['wecom_record_id'] in duplicate_links:
                raise RowSyncError(row['id'], 'Existing remote link has multiple local owners')
        payloads = {}
        for row in rows:
            try:
                payloads[row['id']] = build_values(row, config.fields, config.types, clear_empty=True)
            except ValueError as exc:
                raise RowSyncError(row['id'], str(exc)) from None
        fields = {config.fields[code_column]} | {
            fid for values in payloads.values() for fid, value in values.items() if value is None or value == []}
        before = read_batch(config, ids, codes, fields)
        for row in rows:
            target = [r for r in before if r['record_id'] == row['wecom_record_id']]
            if len(target) != 1:
                if row.get('sync_create_attempted_at'):
                    raise RuntimeError('Created target not yet visible; retain link and retry later')
                raise RowSyncError(row['id'], 'Linked target missing; automatic creation blocked')
            value = _plain_text_cell_value(target[0]['values'].get(config.fields[code_column]))
            if value not in ('', row[code_column]):
                raise RowSyncError(row['id'], 'Linked target code conflicts')
            matches = [r['record_id'] for r in before if
                       _plain_text_cell_value(r['values'].get(config.fields[code_column])) == row[code_column]]
            if matches not in ([], [row['wecom_record_id']]):
                raise RowSyncError(row['id'], 'Business code belongs to another remote row')
        for row in rows:
            cur.execute(f"UPDATE {table} SET sync_status = 'pending', sync_last_attempt_at = clock_timestamp() WHERE id = %s",
                        (row['id'],))
        # Persist pending status before network writes; any ambiguous result stays retryable.
    conn.commit()
    write_interval = float(os.getenv('CRM_WRITE_INTERVAL_SECONDS', '2'))
    if not 0 <= write_interval <= 60:
        raise ValueError('CRM_WRITE_INTERVAL_SECONDS must be between 0 and 60')
    for position, row in enumerate(rows):
        if position and write_interval:
            time.sleep(write_interval)
        # Hold the source lock through this update to prevent concurrent link reassignment.
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(f'SELECT * FROM {table} WHERE id = %s FOR UPDATE', (row['id'],))
            current = cur.fetchone()
            if (current is None or current['wecom_record_id'] != row['wecom_record_id']
                    or current[code_column] != row[code_column] or _version(table, current) != _version(table, row)):
                raise ValueError('Source row changed before batch update; retry from fresh data')
            send_update_record(config.webhook, row['wecom_record_id'], payloads[row['id']])
        conn.commit()
    after = read_batch(config, ids, codes, fields)
    # Verify every row before marking any member of this batch synced.
    for row in rows:
        target = [r for r in after if r['record_id'] == row['wecom_record_id']]
        matches = [r['record_id'] for r in after if
                   _plain_text_cell_value(r['values'].get(config.fields[code_column])) == row[code_column]]
        if len(target) != 1 or matches != [row['wecom_record_id']]:
            raise RuntimeError('Batch identity/code readback not confirmed; rows remain pending')
        for fid, value in payloads[row['id']].items():
            if value is None or value == []:
                actual = target[0]['values'].get(fid)
                checkbox = any(f == fid and config.types[c] == 'checkbox' for c, f in config.fields.items())
                if actual is False and checkbox:
                    continue
                if actual not in (None, '', []):
                    raise RuntimeError('Batch field clear not confirmed; rows remain pending')
    with conn.cursor(row_factory=dict_row) as cur:
        for row in rows:
            cur.execute(f'SELECT * FROM {table} WHERE id = %s FOR UPDATE', (row['id'],))
            current = cur.fetchone()
            if (current is None or current['wecom_record_id'] != row['wecom_record_id']
                    or current[code_column] != row[code_column] or _version(table, current) != _version(table, row)):
                result['pending'] += 1
                continue
            cur.execute(f"UPDATE {table} SET sync_status = 'synced', last_synced_at = clock_timestamp(), "
                        'sync_error = NULL, sync_create_attempted_at = NULL WHERE id = %s', (row['id'],))
            result['synced'] += 1
    conn.commit()
    return result


def sync_row(conn, config, row_id):
    table = config.table
    if table not in TABLES:
        raise ValueError('Unsupported sync table')
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(f'SELECT * FROM {table} WHERE id = %s FOR UPDATE', (row_id,))
        row = cur.fetchone()
        if not row or (table == 'intelligence_runs' and row['run_status'] not in ('success', 'failed')):
            conn.commit()
            return 'skipped'
        code = row[TABLES[table]]
        if not code:
            raise ValueError('Missing database business code; run migration')
        version = _version(table, row)
        values = build_values(row, config.fields, config.types)
        record_id = row['wecom_record_id']
        if config.provider == 'cli' and record_id:
            remote = list(remote_records(config, record_id=record_id,
                          field_ids={config.fields[TABLES[table]]}))
            if len(remote) != 1:
                raise RuntimeError('Linked CRM record missing; automatic recreation blocked')
            remote_code = remote[0]['values'].get(config.fields[TABLES[table]])
            if remote_code not in (None, '', code):
                raise RuntimeError('Linked CRM record business code mismatch; update blocked')
        if not record_id:
            record_id = choose_record(lookup_matches(config, code),
                                      attempted=bool(row['sync_create_attempted_at']))
        if record_id:
            # Also update recovered remote rows with the current payload.
            values = build_values(row, config.fields, config.types, clear_empty=True)
            send_update_record(config.webhook, record_id, values)
            verify_cleared(config, record_id, values)
            if config.provider == 'cli' and lookup_matches(config, code) != [record_id]:
                raise RuntimeError('CRM update identity/code readback not confirmed')
        else:
            from app.intelligence.history import guard_new_run
            guard_new_run(config, row)
            # Intent must survive a crash, timeout or a successful remote create with failed local commit.
            cur.execute(f"UPDATE {table} SET sync_create_attempted_at = clock_timestamp(), "
                        "sync_status = 'creating' WHERE id = %s", (row_id,))
            conn.commit()
            record_id = send_add_record(config.webhook, values)
            if config.provider == 'cli' and lookup_matches(config, code) != [record_id]:
                raise RuntimeError('Webhook/CLI record identity not yet confirmed; creation intent retained')
            # The collector could change this row after the intent commit.
            cur.execute(f'SELECT * FROM {table} WHERE id = %s FOR UPDATE', (row_id,))
            current = cur.fetchone()
            if current is None:
                raise RuntimeError('Source record disappeared during CRM creation')
            if _version(table, current) != version:
                cur.execute(f"UPDATE {table} SET wecom_record_id = %s, sync_status = 'pending', "
                            "sync_error = NULL, sync_create_attempted_at = NULL WHERE id = %s",
                            (record_id, row_id))
                conn.commit()
                return 'pending'
        cur.execute(f"UPDATE {table} SET wecom_record_id = %s, sync_status = 'synced', "
                    "last_synced_at = clock_timestamp(), sync_error = NULL, "
                    'sync_create_attempted_at = NULL WHERE id = %s', (record_id, row_id))
    conn.commit()
    return 'synced'


def sync_once(conn, configs=None):
    from app.intelligence.cli_reader import check_cooldown, CliRateLimitError, CliReadError
    configs = load_configs() if configs is None else configs
    if any(c.provider == 'cli' for c in configs):
        check_cooldown()
    result = dict(synced=0, failed=0, pending=0, skipped=0)
    with conn.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock(hashtext('utide-intelligence:sync')::bigint)")
        locked = cur.fetchone()[0]
    conn.commit()
    if not locked:
        return result | {'busy': True}
    try:
        for config in configs:
            table = config.table
            if table not in TABLES:
                raise ValueError('Unsupported sync table')
            terminal = "AND run_status IN ('success', 'failed')" if table == 'intelligence_runs' else ''
            changed = 'OR updated_at > last_synced_at' if table == 'lead_signals' else 'OR run_finished_at > last_synced_at'
            with conn.cursor() as cur:
                cur.execute(f"SELECT id FROM {table} WHERE (wecom_record_id IS NULL "
                            "OR sync_status IS DISTINCT FROM 'synced' OR last_synced_at IS NULL "
                            f"{changed}) {terminal} ORDER BY sync_last_attempt_at NULLS FIRST, id LIMIT %s",
                            (min(100, max(1, int(os.getenv('CRM_SYNC_BATCH_SIZE', '100')))),))
                ids = [r[0] for r in cur.fetchall()]
            conn.commit()
            if config.provider == 'cli' and ids:
                with conn.cursor() as cur:
                    cur.execute(f"SELECT id, sync_error FROM {table} WHERE id = ANY(%s) "
                                "AND wecom_record_id IS NOT NULL AND wecom_record_id <> ''", (ids,))
                    linked_rows = cur.fetchall()
                    linked = [r[0] for r in linked_rows]
                conn.commit()
                isolated = [r[0] for r in linked_rows if (r[1] or '').startswith('batch-isolate:')
                            and not (r[1] or '').startswith('batch-isolate:CliReadError')]
                normal = [rid for rid in linked if rid not in set(isolated)]
                groups = [normal[start:start + 100] for start in range(0, len(normal), 100)]
                groups += [[rid] for rid in isolated]
                for batch_ids in groups:
                    with conn.cursor() as cur:
                        cur.execute(f'UPDATE {table} SET sync_last_attempt_at = clock_timestamp() WHERE id = ANY(%s)',
                                    (batch_ids,))
                    conn.commit()
                    try:
                        batch = sync_linked_batch(conn, config, batch_ids)
                        for key, count in batch.items():
                            result[key] += count
                    except CliRateLimitError:
                        conn.rollback()
                        raise
                    except CliReadError:
                        conn.rollback()
                        # Transport/shape/query errors are not evidence of 100 corrupt rows.
                        raise
                    except Exception as exc:
                        conn.rollback()
                        with conn.cursor() as cur:
                            cur.execute(f"UPDATE {table} SET sync_status = 'failed', sync_error = %s WHERE id = ANY(%s)",
                                        (f'batch-isolate:{type(exc).__name__}; verify linked target; retry individually', batch_ids))
                        conn.commit()
                        result['failed'] += len(batch_ids)
                        LOG.error('Linked CRM batch failed table=%s count=%s error_type=%s', table, len(batch_ids), type(exc).__name__)
                ids = [rid for rid in ids if rid not in set(linked)]
            for row_id in ids:
                try:
                    with conn.cursor() as cur:
                        cur.execute(f'UPDATE {table} SET sync_last_attempt_at = clock_timestamp() WHERE id = %s', (row_id,))
                    conn.commit()
                    outcome = sync_row(conn, config, row_id)
                    result[outcome] += 1
                except CliRateLimitError:
                    conn.rollback()
                    # Stop both tables immediately; never continue spending quota on the next row.
                    raise
                except CliReadError:
                    conn.rollback()
                    raise
                except Exception as exc:
                    conn.rollback()
                    # Request exception text can contain webhook URLs or tokens. Store only its type.
                    with conn.cursor() as cur:
                        cur.execute(f"UPDATE {table} SET sync_status = CASE "
                                    "WHEN wecom_record_id IS NULL AND sync_create_attempted_at IS NOT NULL "
                                    "THEN 'outcome_unknown' ELSE 'failed' END, sync_error = %s WHERE id = %s",
                                    (f'{type(exc).__name__}: sync failed; verify configuration, remote code and creation intent', row_id))
                    conn.commit()
                    LOG.error('CRM sync failed table=%s id=%s error_type=%s', table, row_id, type(exc).__name__)
                    result['failed'] += 1
        return result
    finally:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(hashtext('utide-intelligence:sync')::bigint)")
        conn.commit()
