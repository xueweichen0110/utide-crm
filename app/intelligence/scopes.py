"""Persistent per-collection work queue in the existing shared logs mount."""
import json
import os
import time
import uuid
from datetime import datetime
from pathlib import Path

TABLES = ('lead_signals', 'intelligence_runs')
_validated = set()


def scope_directory():
    return Path(__file__).resolve().parents[2] / 'logs' / 'collection-scopes'


def database_identity():
    return {k: os.getenv(k, '') for k in ('DB_HOST', 'DB_PORT', 'DB_NAME')}


def write_scope(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    with temporary.open('w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    temporary.replace(path)
    if os.name == 'posix':
        directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)


def load_scope(path):
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.get('version') != 1 or data.get('phase') not in ('collecting', 'ready', 'done', 'blocked'):
        raise ValueError('Invalid collection scope state')
    if data['phase'] != 'collecting':
        if set(data['ids']) != set(TABLES) or set(data['done']) != set(TABLES):
            raise ValueError('Invalid scope tables')
        for table in TABLES:
            ids, done = data['ids'][table], data['done'][table]
            if (any(type(x) is not int or x < 1 for x in ids + done) or len(ids) != len(set(ids))
                    or not set(done) <= set(ids)):
                raise ValueError('Invalid scope IDs/checkpoint')
            blocked = data.get('blocked', {}).get(table, {})
            if any(not str(x).isdigit() or int(x) not in ids for x in blocked):
                raise ValueError('Invalid blocked scope ID')
    return data


def begin_scope(conn):
    with conn.cursor() as cur:
        cur.execute('SELECT clock_timestamp(), COALESCE(MAX(id), 0) FROM public.intelligence_runs')
        started, before = cur.fetchone()
    conn.commit()
    path = scope_directory() / (datetime.now().strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex + '.json')
    from app.intelligence.history import registry_path
    write_scope(path, dict(version=1, phase='collecting', started=started.isoformat(), before_run_id=before,
                           database=database_identity(), history_required=registry_path().exists()))
    return path


def seal_scope(conn, path):
    data = load_scope(path)
    if data['phase'] != 'collecting':
        return
    if data.get('database') != database_identity():
        raise ValueError('Collection scope database configuration changed')
    with conn.cursor() as cur:
        cur.execute('SELECT id FROM public.lead_signals WHERE updated_at >= %s ORDER BY id', (data['started'],))
        leads = [r[0] for r in cur.fetchall()]
        cur.execute('SELECT id FROM public.intelligence_runs WHERE id > %s ORDER BY id', (data['before_run_id'],))
        runs = [r[0] for r in cur.fetchall()]
    conn.commit()
    data.update(phase='ready', ids=dict(lead_signals=leads, intelligence_runs=runs),
                done={t: [] for t in TABLES}, retry_at=0)
    write_scope(path, data)


def recover_scopes(conn):
    for path in sorted(scope_directory().glob('*.json')):
        if load_scope(path)['phase'] == 'collecting':
            seal_scope(conn, path)


def completed_ids(conn, table, ids):
    if not ids:
        return []
    changed = 'updated_at' if table == 'lead_signals' else 'run_finished_at'
    with conn.cursor() as cur:
        cur.execute(f"SELECT id FROM {table} WHERE id = ANY(%s) AND sync_status = 'synced' "
                    "AND wecom_record_id IS NOT NULL AND wecom_record_id <> '' "
                    f'AND last_synced_at IS NOT NULL AND {changed} <= last_synced_at', (ids,))
        result = [r[0] for r in cur.fetchall()]
    conn.commit()
    return result


def queue_status():
    counts = dict(collecting=0, ready=0, done=0, blocked=0)
    for path in scope_directory().glob('*.json'):
        counts[load_scope(path)['phase']] += 1
    return counts


def consume_scopes(conn):
    from app.intelligence.crm_sync import load_configs, RowSyncError, SYNC_TABLES
    from app.intelligence.scoped_writer import sync_scope_batch
    from app.intelligence.cli_reader import (check_cooldown, request_budget, validate_fields,
                                             CliReadError, _state_path)
    ready = [(p, load_scope(p)) for p in sorted(scope_directory().glob('*.json'))]
    ready = [(p, d) for p, d in ready if d['phase'] == 'ready' and d.get('retry_at', 0) <= time.time()]
    if not ready:
        return {'idle': True, 'cli_requests': 0}
    with conn.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock(hashtext('utide-intelligence:sync')::bigint)")
        locked = cur.fetchone()[0]
    conn.commit()
    if not locked:
        return {'busy': True}
    path, data = ready[0]
    result = dict(scope=path.name, synced=0, pending=0, skipped=0, failed=0)
    usage = {'used': 0}
    try:
        # Reread after lock acquisition; another consumer may have advanced it.
        data = load_scope(path)
        if data['phase'] != 'ready':
            return {'idle': True}
        if data.get('database') != database_identity():
            raise ValueError('Scope belongs to another database configuration')
        from app.intelligence.history import registry_path, load_registry
        if data.get('history_required') and not registry_path().exists():
            raise ValueError('Required history registry is missing')
        check_cooldown()
        configs = {c.table: c for c in load_configs()}
        data.setdefault('blocked', {t: {} for t in TABLES})
        batch_size = max(1, min(50, int(os.getenv('CRM_SCOPE_BATCH_SIZE', '50'))))
        budget = max(3, int(os.getenv('CRM_SCOPE_MAX_CLI_REQUESTS', '16')))
        with request_budget(budget) as usage:
            for table in TABLES:
                if table not in SYNC_TABLES:
                    # 运行记录表只保留在 PostgreSQL，批次内直接记为完成，不产生 CRM 写入。
                    data['done'][table] = sorted(set(data['ids'][table]))
                    continue
                config = configs[table]
                load_registry(config)
                if config.provider != 'cli':
                    raise ValueError('Scoped sync requires CLI reader')
                remaining = [x for x in data['ids'][table] if x not in set(data['done'][table])
                             and str(x) not in data['blocked'][table]]
                already = completed_ids(conn, table, remaining)
                data['done'][table] = sorted(set(data['done'][table]) | set(already))
                remaining = [x for x in remaining if x not in set(already)]
                if not remaining:
                    continue
                metadata_key = (config.lookup['doc_id'], config.lookup['sheet_id'], tuple(config.fields.items()), tuple(config.types.items()), tuple(config.titles.items()))
                if metadata_key not in _validated:
                    validate_fields(config)
                    _validated.add(metadata_key)
                for start in range(0, len(remaining), batch_size):
                    ids = remaining[start:start + batch_size]
                    try:
                        outcome = sync_scope_batch(conn, config, ids)
                    except RowSyncError as exc:
                        conn.rollback()
                        if exc.row_id not in ids:
                            raise ValueError('Row error not part of current scope batch')
                        data['blocked'][table][str(exc.row_id)] = str(exc)
                        result['failed'] += 1
                        write_scope(path, data)
                        # No immediate per-row probes; eligible peers remain for the next pass.
                        continue
                    for key in ('synced', 'pending', 'skipped', 'failed'):
                        result[key] += outcome.get(key, 0)
                    done = completed_ids(conn, table, ids)
                    data['done'][table] = sorted(set(data['done'][table]) | set(done))
                    write_scope(path, data)
        if all(set(data['done'][t]) == set(data['ids'][t]) for t in TABLES):
            data['phase'] = 'done'
        elif all(set(data['done'][t]) | {int(x) for x in data['blocked'][t]} == set(data['ids'][t]) for t in TABLES):
            data['phase'] = 'blocked'
        data['retry_at'] = time.time() + 1800 if data['phase'] != 'done' else 0
        data.pop('last_error', None)
        write_scope(path, data)
        return result | {'phase': data['phase'], 'cli_invocations': usage['used'],
                          'blocked_ids': {t: list(data['blocked'][t]) for t in TABLES}}
    except Exception as exc:
        conn.rollback()
        until = time.time() + max(300, int(os.getenv('CRM_SCOPE_RETRY_SECONDS', '3600')))
        if _state_path().exists():
            until = max(until, float(json.loads(_state_path().read_text())['until']))
        data['retry_at'] = until
        # CLI diagnostics are sanitized by the adapter. Never persist raw HTTP/DB errors.
        data['last_error'] = str(exc) if isinstance(exc, CliReadError) else type(exc).__name__
        write_scope(path, data)
        return result | {'deferred': True, 'retry_at': until, 'error': data['last_error'], 'cli_invocations': usage['used']}
    finally:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(hashtext('utide-intelligence:sync')::bigint)")
        conn.commit()
