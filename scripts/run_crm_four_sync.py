"""Bounded four-table projection. Default is a read-only configuration probe."""
import argparse
from collections import deque
from contextlib import redirect_stdout, redirect_stderr
import json
import os
import sys
from urllib.parse import urlsplit

from app.db import get_connection
from app import sync_engine as engine

WEBHOOKS = {
    'customers': 'WECOM_CUSTOMERS_WEBHOOK_URL',
    'contacts': 'WECOM_CONTACTS_WEBHOOK_URL',
    'opportunities': 'WECOM_OPPORTUNITIES_WEBHOOK_URL',
    'sales_activities': 'WECOM_SALES_ACTIVITIES_WEBHOOK_URL',
}
CONFIG = {
    'customers': ('CUSTOMER', 'customer_code', None),
    'contacts': ('CONTACT', 'contact_code', '_validate_contact'),
    'opportunities': ('OPPORTUNITY', 'db_opportunity_code', '_validate_opportunity'),
    'sales_activities': ('SALES_ACTIVITY', 'db_activity_code', '_validate_sales_activity'),
}


def select_records(rows, limit):
    owners = {}
    for row in rows:
        owners.setdefault(row.get('salesperson_userid'), deque()).append(row)
    queues = deque(owners.values())
    selected = []
    while queues and len(selected) < limit:
        queue = queues.popleft()
        selected.append(queue.popleft())
        if queue:
            queues.append(queue)
    return selected


class Quiet:
    # Existing engine diagnostics may contain private webhook URLs.
    def write(self, value):
        return len(value)

    def flush(self):
        pass


def run(expected_db, *, apply=False, limit=20):
    if not 1 <= limit <= 50:
        raise ValueError('limit must be between 1 and 50')
    configured = {}
    for table, name in WEBHOOKS.items():
        url = urlsplit(os.getenv(name, '').strip())
        configured[table] = url.scheme in ('https', 'http') and bool(url.netloc)
    result = {'mode': 'apply' if apply else 'probe', 'webhooks': configured}
    if not all(configured.values()):
        return dict(result, state='configuration_missing')
    with get_connection() as conn:
        with conn.cursor() as cur:
            if not apply:
                cur.execute('SET TRANSACTION READ ONLY')
            cur.execute('SELECT current_database()')
            database = cur.fetchone()[0]
            if database != expected_db:
                raise ValueError('Unexpected database; stopped')
            result['database'] = database
            if apply:
                cur.execute("SELECT pg_try_advisory_lock(hashtext('utide:crm:four-table-sync'))")
                if not cur.fetchone()[0]:
                    return dict(result, state='already_running')
        try:
            tables = {}
            for table, (prefix, code, validator) in CONFIG.items():
                getter = getattr(engine, 'get_pending_' + table)
                rows = getter(conn)
                uncertain = [r for r in rows if not r.get('wecom_record_id') and str(r.get('sync_error') or '').startswith('ADD_RESULT_UNCONFIRMED:')]
                uncertain_ids = {r['id'] for r in uncertain}
                eligible = [r for r in rows if r['id'] not in uncertain_ids]
                selected = select_records(eligible, limit)
                info = {'pending_candidates': len(rows), 'requires_reconciliation': len(uncertain), 'selected': len(selected)}
                tables[table] = info
                if apply and selected:
                    with redirect_stdout(Quiet()), redirect_stderr(Quiet()):
                        engine._sync_records(conn, os.environ[WEBHOOKS[table]].strip(), selected,
                            table_name=table, code_field=code,
                            field_map=getattr(engine, prefix + '_FIELD_MAP'),
                            field_types=getattr(engine, prefix + '_FIELD_TYPES'),
                            validate_record=getattr(engine, validator) if validator else None)
                    remaining_ids = {r['id'] for r in getter(conn)}
                    info['still_pending'] = sum(r['id'] in remaining_ids for r in selected)
            result['tables'] = tables
            attention = any(t['requires_reconciliation'] or t.get('still_pending', 0) for t in tables.values())
            result['state'] = 'attention_required' if attention else ('completed' if apply else 'ready')
            return result
        finally:
            if apply:
                conn.rollback()
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_unlock(hashtext('utide:crm:four-table-sync'))")
                conn.commit()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-db', required=True)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--limit', type=int, default=20)
    args = parser.parse_args()
    try:
        outcome = run(args.expected_db, apply=args.apply, limit=args.limit)
        print(json.dumps(outcome, ensure_ascii=False))
        sys.exit(0 if outcome['state'] in ('ready', 'completed', 'already_running') else 2)
    except Exception as exc:
        print(json.dumps({'state': 'failed', 'error_type': type(exc).__name__}))
        sys.exit(1)
