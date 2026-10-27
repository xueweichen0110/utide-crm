"""Preview or explicitly restore missing lead_signals CRM links. Never writes to CRM."""
from __future__ import annotations

import argparse
import json
from collections import defaultdict

from psycopg.rows import dict_row

KEYS = ('product_name', 'company_name', 'signal_source', 'source_record_id')


def event_key(row):
    return tuple(str(row.get(key) or '').strip() for key in KEYS)


def plan_links(local, remote):
    by_key, remote_by_key = defaultdict(list), defaultdict(list)
    links = [row['wecom_record_id'] for row in local if row.get('wecom_record_id')]
    if len(links) != len(set(links)):
        raise ValueError('Duplicate existing local CRM links; reconcile manually')
    linked_ids = set(links)
    for row in local:
        by_key[event_key(row)].append(row)
    for row in remote:
        remote_by_key[event_key(row)].append(row)
    plan = []
    used = set()
    for row in remote:
        if row.get('market_intelligence_code') or row['record_id'] in linked_ids:
            continue
        key = event_key(row)
        if not all(key):
            raise ValueError('Missing remote business key; cannot restore link')
        if len(remote_by_key[key]) != 1:
            raise ValueError('Duplicate remote business keys; cannot choose a row')
        matches = by_key[key]
        if len(matches) != 1:
            raise ValueError('Expected a unique local candidate for every unlinked remote row')
        match = matches[0]
        if match.get('wecom_record_id'):
            raise ValueError('Local candidate already linked to another CRM row')
        if not match.get('market_intelligence_code') or match['id'] in used:
            raise ValueError('Missing business code or repeated local candidate')
        used.add(match['id'])
        plan.append({'id': match['id'], 'record_id': row['record_id'], 'code': match['market_intelligence_code']})
    return plan


def main():
    from app.intelligence.runtime import connect
    from app.intelligence.crm_sync import load_configs, remote_records
    from app.intelligence.cli_reader import CliReadError
    from app.wecom_client import _plain_text_cell_value

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Write only missing PostgreSQL links')
    parser.add_argument('--expected-count', type=int, help='Required exact number of links when applying')
    args = parser.parse_args()
    if args.apply and (args.expected_count is None or args.expected_count < 0):
        parser.error('--apply requires a nonnegative --expected-count')
    try:
        config = next(c for c in load_configs() if c.table == 'lead_signals')
        columns = (*KEYS, 'market_intelligence_code')
        remote = []
        for row in remote_records(config, field_ids={config.fields[c] for c in columns}):
            remote.append({'record_id': row['record_id']} | {
                c: _plain_text_cell_value(row['values'].get(config.fields[c])) for c in columns})
        with connect() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                if args.apply:
                    cur.execute("SELECT pg_try_advisory_xact_lock(hashtext('utide-intelligence:sync')::bigint) AS locked")
                    if not cur.fetchone()['locked']:
                        raise ValueError('Synchronizer busy; stop it before applying links')
                cur.execute('SELECT id, market_intelligence_code, wecom_record_id, '
                            'product_name, company_name, signal_source, source_record_id FROM lead_signals' +
                            (' FOR UPDATE' if args.apply else ''))
                plan = plan_links(cur.fetchall(), remote)
                if args.apply:
                    if len(plan) != args.expected_count:
                        raise ValueError(f'Candidate count changed: expected {args.expected_count}, got {len(plan)}; no links applied')
                    for link in plan:
                        cur.execute("UPDATE lead_signals SET wecom_record_id = %s, sync_status = 'pending', "
                                    "sync_error = NULL WHERE id = %s AND market_intelligence_code = %s "
                                    "AND (wecom_record_id IS NULL OR wecom_record_id = '') "
                                    'AND NOT EXISTS (SELECT 1 FROM lead_signals AS other '
                                    'WHERE other.wecom_record_id = %s AND other.id <> %s) RETURNING id',
                                    (link['record_id'], link['id'], link['code'], link['record_id'], link['id']))
                        if cur.fetchone() is None:
                            raise ValueError('Local link changed during reconciliation; all updates rolled back')
                    conn.commit()
                else:
                    conn.rollback()
        print(json.dumps({'mode': 'applied' if args.apply else 'preview', 'count': len(plan),
                          'links': plan, 'crm_writes': 0}, ensure_ascii=False))
        return 0
    except Exception as exc:
        message = str(exc) if isinstance(exc, (ValueError, CliReadError)) else type(exc).__name__
        print(json.dumps({'error': message}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
