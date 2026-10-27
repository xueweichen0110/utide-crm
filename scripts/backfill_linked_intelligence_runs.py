"""Preview or update existing linked run rows only. Never creates or deletes CRM rows."""
import argparse
import json
from zoneinfo import ZoneInfo


def check_target(local, remote, fields):
    from app.wecom_client import _plain_text_cell_value
    if not local.get('wecom_record_id') or remote['record_id'] != local['wecom_record_id']:
        raise ValueError('Missing or changed existing link')
    for column in ('product_name', 'source_name', 'run_started_at'):
        expected = local[column]
        if column == 'run_started_at':
            expected = expected.astimezone(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d %H:%M:%S')
        actual = _plain_text_cell_value(remote['values'].get(fields[column]))
        if actual != expected:
            raise ValueError('Linked target identity mismatch: ' + column)
    code = _plain_text_cell_value(remote['values'].get(fields['run_code']))
    if not local.get('run_code') or code not in ('', local['run_code']):
        raise ValueError('Linked target code mismatch')


def main():
    from psycopg.rows import dict_row
    from app.intelligence.runtime import connect
    from app.intelligence.crm_sync import load_configs, remote_records, sync_linked_batch
    from app.intelligence.cli_reader import validate_fields, check_cooldown

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit', type=int, default=10)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--batch-size', type=int, default=50)
    args = parser.parse_args()
    if not 1 <= args.limit <= 5000 or not 1 <= args.batch_size <= 100:
        parser.error('--limit must be 1..5000 and --batch-size must be 1..100')
    config = next(c for c in load_configs() if c.table == 'intelligence_runs')
    check_cooldown()
    validate_fields(config)
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(hashtext('utide-intelligence:sync')::bigint)")
            if not cur.fetchone()[0]:
                raise ValueError('Synchronizer busy')
        conn.commit()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT id FROM public.intelligence_runs
                    WHERE wecom_record_id IS NOT NULL AND wecom_record_id <> ''
                      AND run_status IN ('success', 'failed')
                      AND sync_status IS DISTINCT FROM 'synced'
                    ORDER BY id LIMIT %s
                """, (args.limit,))
                ids = [r[0] for r in cur.fetchall()]
            conn.commit()
            if not ids:
                print(json.dumps(dict(mode='applied' if args.apply else 'preview', completed=0,
                                      crm_creates=0, crm_deletes=0)), flush=True)
                return
            columns = ('product_name', 'source_name', 'run_started_at', 'run_code')
            # Full cursor scan preserves seconds; query-by-ID returns rounded serial dates.
            remote = {r['record_id']: r for r in remote_records(
                config, field_ids={config.fields[c] for c in columns})}
            done = 0
            checked = []
            for rid in ids:
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute('SELECT * FROM public.intelligence_runs WHERE id = %s FOR UPDATE', (rid,))
                    row = cur.fetchone()
                    if not row or row['run_status'] not in ('success', 'failed'):
                        raise ValueError('Local run disappeared or changed status')
                    target = remote.get(row['wecom_record_id'])
                    if target is None:
                        raise ValueError('Linked target absent; no automatic recreation')
                    check_target(row, target, config.fields)
                    cur.execute('SELECT count(*) AS n FROM public.intelligence_runs WHERE wecom_record_id = %s',
                                (row['wecom_record_id'],))
                    if cur.fetchone()['n'] != 1:
                        raise ValueError('Duplicate local link')
                # Release read locks; the batch writer locks and rechecks the current source.
                conn.rollback()
                checked.append(rid)
            for start in range(0, len(checked), args.batch_size):
                batch_ids = checked[start:start + args.batch_size]
                if args.apply:
                    outcome = sync_linked_batch(conn, config, batch_ids)
                    done += outcome['synced']
                    print(json.dumps(dict(batch=start // args.batch_size + 1, **outcome)), flush=True)
                else:
                    done += len(batch_ids)
                    print(json.dumps(dict(outcome='preview', ids=batch_ids)), flush=True)
            print(json.dumps(dict(mode='applied' if args.apply else 'preview', completed=done,
                                  crm_creates=0, crm_deletes=0)), flush=True)
        finally:
            conn.rollback()
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(hashtext('utide-intelligence:sync')::bigint)")
            conn.commit()


if __name__ == '__main__':
    main()
