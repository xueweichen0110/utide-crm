"""Standalone collection / two-table synchronization command line."""
from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import threading
import time
from pathlib import Path
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler

from app.db import get_connection
from app.intelligence.crm_sync import TABLES, SYNC_TABLES, load_configs, lookup_matches, sync_once

LOG = logging.getLogger('intelligence-runtime')
ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / 'logs'


def connect():
    if not all(os.getenv(name) for name in ('DB_HOST', 'DB_NAME', 'DB_USER', 'DB_PASSWORD')):
        raise ValueError('DB_HOST, DB_NAME, DB_USER and DB_PASSWORD are required')
    conn = get_connection()
    # Our SQL is scoped to the public schema; do not depend on an account search_path.
    with conn.cursor() as cur:
        cur.execute('SET search_path TO public')
    conn.commit()
    return conn


def collect_once():
    from scripts.run_daily_intelligence import main
    from app.intelligence.scopes import begin_scope, seal_scope, recover_scopes
    with connect() as lock_conn:
        with lock_conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(hashtext('utide-intelligence:collector')::bigint)")
            if not cur.fetchone()[0]:
                return {'busy': True}
        lock_conn.commit()
        # Only this package's collector may use this lock; old collectors must be stopped first.
        with lock_conn.cursor() as cur:
            cur.execute("UPDATE intelligence_runs SET run_status = 'failed', run_finished_at = clock_timestamp(), "
                        "sync_status = 'pending', error_message = 'Collector interrupted before completion' "
                        "WHERE run_status = 'running'")
        lock_conn.commit()
        recover_scopes(lock_conn)
        scope = begin_scope(lock_conn)
        try:
            result = main()
            return result | {'scope': scope.name}
        finally:
            try:
                seal_scope(lock_conn, scope)
            finally:
                with lock_conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_unlock(hashtext('utide-intelligence:collector')::bigint)")
                lock_conn.commit()


def synchronize_once(backlog=False):
    with connect() as conn:
        if backlog:
            return sync_once(conn, load_configs())
        from app.intelligence.scopes import consume_scopes
        return consume_scopes(conn)


def build_scheduler(mode):
    scheduler = BackgroundScheduler(timezone=ZoneInfo(os.getenv('SCHEDULER_TIMEZONE', 'Asia/Shanghai')))
    options = dict(id=mode, max_instances=1, coalesce=True, misfire_grace_time=1800)
    if mode == 'collector':
        hours = sorted({int(h.strip()) for h in os.getenv('MARKET_INTELLIGENCE_HOURS', '9').split(',')})
        if not hours or any(h < 0 or h > 23 for h in hours):
            raise ValueError('MARKET_INTELLIGENCE_HOURS must contain hours 0..23')
        scheduler.add_job(run_job, 'cron', hour=','.join(map(str, hours)), minute=0,
                          args=[mode], **options)
    elif mode == 'sync':
        seconds = int(os.getenv('CRM_SYNC_INTERVAL_SECONDS', '60'))
        if seconds < 10:
            raise ValueError('CRM_SYNC_INTERVAL_SECONDS must be at least 10')
        scheduler.add_job(run_job, 'interval', seconds=seconds, args=[mode], **options)
    else:
        raise ValueError('Unknown scheduler mode')
    return scheduler


def run_job(mode):
    try:
        result = collect_once() if mode == 'collector' else synchronize_once()
        log = LOG.warning if result.get('deferred') or result.get('failed') or result.get('phase') == 'blocked' else LOG.info
        log('%s result=%s', mode, json.dumps(result))
        return result
    except Exception as exc:
        # Never log request URLs, tokens, connection strings, or exception payloads.
        LOG.error('%s job failed error_type=%s; check preflight and status', mode, type(exc).__name__)
        return {'failed': 1}


def schema_check(conn, *, finish_transaction=True):
    required = {
        'lead_signals': {'id', 'product_name', 'company_name', 'signal_type', 'signal_source',
            'source_record_id', 'source_url', 'evidence', 'sponsor_class', 'study_status',
            'product_is_intervention', 'trial_has_us_location', 'intervention_names', 'lead_score',
            'priority_level', 'signal_category', 'jurisdiction', 'raw_data', 'updated_at',
            'market_intelligence_code', 'wecom_record_id', 'sync_status', 'last_synced_at',
            'sync_error', 'sync_create_attempted_at', 'sync_last_attempt_at'},
        'intelligence_runs': {'id', 'product_name', 'source_name', 'run_started_at', 'run_finished_at',
            'run_status', 'error_message', 'records_found', 'records_inserted', 'records_updated',
            'records_unchanged', 'run_code', 'wecom_record_id', 'sync_status', 'last_synced_at',
            'sync_error', 'sync_create_attempted_at', 'sync_last_attempt_at'},
    }
    with conn.cursor() as cur:
        for table, names in required.items():
            cur.execute('SELECT column_name FROM information_schema.columns '
                        "WHERE table_schema = 'public' AND table_name = %s", (table,))
            missing = names - {r[0] for r in cur.fetchall()}
            if missing:
                raise ValueError(f'Schema incomplete for {table}; missing columns: {sorted(missing)}')
        cur.execute("SELECT count(*) FROM lead_signals WHERE source_record_id IS NULL OR btrim(source_record_id) = ''")
        if cur.fetchone()[0]:
            raise ValueError('Legacy signals have missing source IDs; manual reconciliation required')
        cur.execute('SELECT count(*) FROM (SELECT 1 FROM lead_signals GROUP BY product_name, '
                    'company_name, signal_source, source_record_id HAVING count(*) > 1) AS d')
        if cur.fetchone()[0]:
            raise ValueError('Duplicate signal keys; manual reconciliation required')
        cur.execute("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgenabled <> 'D' "
                    "AND (tgrelid = 'public.lead_signals'::regclass AND tgname = 'lead_signals_set_market_intelligence_code' "
                    "OR tgrelid = 'public.intelligence_runs'::regclass AND tgname = 'intelligence_runs_set_code')")
        if cur.fetchone()[0] != 2:
            raise ValueError('Missing business code triggers; run migration')
        for table, code in TABLES.items():
            cur.execute("SELECT array_agg(a.attname ORDER BY k.n) FROM pg_index i "
                        "CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY k(attnum,n) "
                        "JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = k.attnum "
                        "WHERE i.indrelid = %s::regclass AND i.indisunique AND i.indisvalid "
                        "AND i.indpred IS NULL AND i.indexprs IS NULL GROUP BY i.indexrelid", (table,))
            indexes = {tuple(r[0]) for r in cur.fetchall()}
            if (code,) not in indexes or (table == 'lead_signals' and
                ('product_name', 'company_name', 'signal_source', 'source_record_id') not in indexes):
                raise ValueError(f'Missing required unique indexes for {table}; run migration')
    if finish_transaction:
        conn.rollback()


def preflight(remote=False):
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute('SET TRANSACTION READ ONLY')
        schema_check(conn)
    result = {'database': 'ok'}
    if remote:
        from app.intelligence.crm_sync import remote_records
        from app.intelligence.history import load_registry, is_registered, KEYS
        for config in load_configs():
            if config.provider == 'cli':
                from app.intelligence.cli_reader import validate_fields
                validate_fields(config)
            history = load_registry(config)
            columns = [TABLES[config.table]] + (list(KEYS) if history else [])
            rows = list(remote_records(config, field_ids={config.fields[c] for c in columns}))
            code_field = config.fields[TABLES[config.table]]
            from app.wecom_client import _plain_text_cell_value
            codes = [_plain_text_cell_value(r['values'].get(code_field)) for r in rows]
            nonempty = [c for c in codes if c]
            if len(nonempty) != len(set(nonempty)):
                raise ValueError(f'Duplicate remote business codes in {config.table}')
            with connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(f'SELECT wecom_record_id, {TABLES[config.table]} FROM {config.table} '
                                'WHERE wecom_record_id IS NOT NULL')
                    linked = dict(cur.fetchall())
            needs_backfill = 0
            deferred = 0
            for row, code in zip(rows, codes):
                expected = linked.get(row['record_id'])
                if not code:
                    if expected is None:
                        projected = {'record_id': row['record_id']} | {
                            c: _plain_text_cell_value(row['values'].get(config.fields[c])) for c in KEYS if c in config.fields}
                        if is_registered(history, projected):
                            deferred += 1
                            continue
                        raise ValueError(f'Remote {config.table} has unlinked rows without business codes; reconcile before start')
                    needs_backfill += 1
                elif expected is not None and code != expected:
                    raise ValueError(f'Remote business code conflicts with database linkage in {config.table}')
            result[config.table] = {'query': 'ok', 'records': len(rows), 'linked_codes_to_backfill': needs_backfill,
                                    'historical_rows_deferred': deferred}
    return result


def migrate():
    sql_dir = ROOT / 'sql'
    paths = [sql_dir / '001_intelligence_tables.sql', sql_dir / '002_runtime.sql']
    if not all(p.exists() for p in paths):
        raise ValueError('Run migration from the standalone release directory')
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL lock_timeout = '10s'")
            for path in paths:
                sql = '\n'.join(line for line in path.read_text(encoding='utf-8-sig').splitlines()
                                if line.strip().upper() not in ('BEGIN;', 'COMMIT;'))
                cur.execute(sql, prepare=False)
        schema_check(conn, finish_transaction=False)
        conn.commit()
    return {'migration': 'ok'}


def status():
    result = {}
    with connect() as conn:
        with conn.cursor() as cur:
            for table in SYNC_TABLES:
                cur.execute(f'SELECT sync_status, count(*) FROM {table} GROUP BY sync_status')
                counts = {str(r[0]): r[1] for r in cur.fetchall()}
                cur.execute(f'SELECT id, {TABLES[table]}, sync_status, sync_error FROM {table} '
                            "WHERE sync_status IN ('failed', 'outcome_unknown', 'creating') ORDER BY id LIMIT 20")
                issues = [dict(id=r[0], code=r[1], status=r[2], has_error=bool(r[3])) for r in cur.fetchall()]
                result[table] = {'counts': counts, 'issues_first_20': issues}
    from app.intelligence.scopes import queue_status
    result['collection_scopes'] = queue_status()
    return result


def retry_create(table, row_id):
    """Explicit operator action after independently confirming the remote create is absent."""
    from app.intelligence.crm_sync import lookup_matches
    config = next(c for c in load_configs() if c.table == table)
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_xact_lock(hashtext('utide-intelligence:sync')::bigint)")
            if not cur.fetchone()[0]:
                raise RuntimeError('Synchronizer busy; stop it before retry-create')
            cur.execute(f'SELECT {TABLES[table]}, wecom_record_id FROM {table} WHERE id = %s FOR UPDATE', (row_id,))
            row = cur.fetchone()
            if row is None or row[1] or lookup_matches(config, row[0]):
                raise ValueError('Record absent locally or already exists remotely; cannot reset creation intent')
            cur.execute(f"UPDATE {table} SET sync_create_attempted_at = NULL, sync_status = 'pending', "
                        'sync_error = NULL WHERE id = %s', (row_id,))
        conn.commit()
    return {'retry_create': table, 'id': row_id}


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('collector', 'sync', 'collect-once', 'sync-once',
                                          'preflight', 'migrate', 'status', 'health', 'retry-create'))
    parser.add_argument('--crm', action='store_true', help='Read-only remote CRM query during preflight')
    parser.add_argument('--backlog', action='store_true', help='Explicit legacy backlog mode for sync-once only')
    parser.add_argument('--table', choices=tuple(TABLES))
    parser.add_argument('--id', type=int)
    parser.add_argument('--confirm-remote-absent', action='store_true')
    args = parser.parse_args()
    if args.backlog and args.command != 'sync-once':
        parser.error('--backlog is allowed only with sync-once')
    if args.command == 'health':
        if args.table:
            parser.error('health uses WORKER_MODE, not --table')
        heartbeat = STATE / (os.environ['WORKER_MODE'] + '.heartbeat')
        return 0 if heartbeat.exists() and time.time() - heartbeat.stat().st_mtime < 120 else 1
    try:
        if args.command in ('collector', 'sync'):
            preflight(remote=False)
            scheduler = build_scheduler(args.command)
            stopped = threading.Event()
            for sig in (signal.SIGINT, signal.SIGTERM):
                signal.signal(sig, lambda *_: stopped.set())
            scheduler.start()
            STATE.mkdir(exist_ok=True)
            LOG.info('worker=%s started jobs=%s', args.command, [str(j.trigger) for j in scheduler.get_jobs()])
            try:
                while not stopped.wait(10):
                    (STATE / (args.command + '.heartbeat')).touch()
            finally:
                scheduler.shutdown(wait=True)
            return 0
        if args.command == 'preflight':
            result = preflight(args.crm)
        elif args.command == 'migrate':
            result = migrate()
        elif args.command == 'status':
            result = status()
        elif args.command == 'retry-create':
            if not args.table or not args.id or not args.confirm_remote_absent:
                parser.error('retry-create requires --table, --id and --confirm-remote-absent')
            result = retry_create(args.table, args.id)
        else:
            preflight(remote=args.command == 'sync-once' and args.backlog)
            result = collect_once() if args.command == 'collect-once' else synchronize_once(backlog=args.backlog)
        print(json.dumps(result, ensure_ascii=False))
        if result.get('busy'):
            return 2
        return 1 if result.get('failed') or result.get('deferred') or result.get('phase') == 'blocked' or result.get('clinical_failed') or result.get('fda_failed') else 0
    except Exception as exc:
        # Local ValueError messages contain configuration names only; HTTP/DB messages may contain secrets.
        from app.intelligence.cli_reader import CliReadError
        from app.wecom_client import WeComReadError
        detail = str(exc) if isinstance(exc, (ValueError, CliReadError, WeComReadError)) else type(exc).__name__
        LOG.error('command=%s failed: %s', args.command, detail)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
