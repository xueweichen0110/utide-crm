"""Explicit, document-bound historical run exclusions; strict by default."""
import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

KEYS = ('product_name', 'source_name', 'run_started_at', 'run_finished_at')
_activated = set()


def registry_path():
    return Path(os.getenv('INTELLIGENCE_HISTORY_FILE', str(
        Path(__file__).resolve().parents[2] / 'logs' / 'intelligence-history.json')))


def identity(row):
    return tuple(str(row.get(k) or '').strip() for k in KEYS)


def make_registry(report, config, source_sha256):
    if config.table != 'intelligence_runs':
        raise ValueError('Only historical run records may be deferred')
    entries = report['evidence']
    if len(entries) != report['summary']['unlinked_without_code']:
        raise ValueError('Audit count mismatch')
    records, seen = [], set()
    for entry in entries:
        row = entry['remote']
        if (entry['category'] not in ('duplicate_identity_verified', 'no_exact_match')
                or row.get('run_code') or not all(identity(row)[:3])
                or not row.get('record_id') or row['record_id'] in seen):
            raise ValueError('Audit contains an unsupported historical row; no registry written')
        datetime.strptime(row['run_started_at'], '%Y-%m-%d %H:%M:%S')
        seen.add(row['record_id'])
        records.append(dict(record_id=row['record_id'], run_code='', category=entry['category'],
                            **dict(zip(KEYS, identity(row)))))
    return dict(version=1, doc_id=config.lookup['doc_id'], sheet_id=config.lookup['sheet_id'],
                source_sha256=source_sha256, count=len(records), records=sorted(records, key=lambda r: r['record_id']))


def load_registry(config):
    if config.table != 'intelligence_runs':
        return {}
    scope = (config.lookup.get('doc_id'), config.lookup.get('sheet_id'))
    if not registry_path().exists():
        if scope in _activated:
            raise ValueError('Active history registry disappeared; automatic creation blocked')
        return {}
    data = json.loads(registry_path().read_text(encoding='utf-8'))
    if (data.get('version') != 1 or data.get('doc_id') != config.lookup['doc_id']
            or data.get('sheet_id') != config.lookup['sheet_id']):
        raise ValueError('History registry document/sheet mismatch')
    result = {}
    for row in data['records']:
        rid = row.get('record_id')
        if not isinstance(rid, str) or not rid or rid in result or row.get('run_code'):
            raise ValueError('Invalid or repeated history registry ID')
        if not all(identity(row)[:3]):
            raise ValueError('History registry has incomplete run identity')
        datetime.strptime(row['run_started_at'], '%Y-%m-%d %H:%M:%S')
        result[rid] = row
    if len(result) != data['count']:
        raise ValueError('History registry count mismatch')
    _activated.add(scope)
    return result


def is_registered(registry, row):
    old = registry.get(row['record_id'])
    if old is None:
        return False
    if identity(old) != identity(row):
        raise ValueError('Registered history row identity changed; reconcile before start')
    return True


def guard_new_run(config, row):
    if config.table != 'intelligence_runs':
        return
    registry = load_registry(config)
    if not registry:
        return
    started = row['run_started_at']
    if started.tzinfo is None:
        raise ValueError('New run timestamp must include timezone')
    key = (str(row['product_name']).strip(), str(row['source_name']).strip(),
           started.astimezone(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d %H:%M:%S'))
    if any(identity(old)[:3] == key for old in registry.values()):
        raise ValueError('Historical run identity overlaps new unlinked run; automatic creation blocked')
