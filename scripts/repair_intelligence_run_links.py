"""Preview or restore unique historical run links; never writes CRM or deletes rows."""
import argparse
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def link_plan(entries):
    plan = []
    used_local, used_remote = set(), set()
    for entry in entries:
        if entry['category'] != 'link_candidate':
            continue
        row, remote = entry['local_candidates'][0], entry['remote']
        if (row.get('wecom_record_id') or row.get('sync_create_attempted_at')
                or row.get('run_status') not in ('success', 'failed') or not row.get('run_code')):
            raise ValueError('Candidate has an existing link, unresolved creation, or nonterminal status')
        if row['id'] in used_local or remote['record_id'] in used_remote:
            raise ValueError('Repeated local or remote candidate')
        used_local.add(row['id'])
        used_remote.add(remote['record_id'])
        plan.append(dict(id=row['id'], code=row['run_code'], record_id=remote['record_id']))
    return plan


def main():
    from psycopg.rows import dict_row
    from audit_intelligence_runs import audit, KEYS
    from app.intelligence.runtime import connect
    from app.intelligence.crm_sync import load_configs, remote_records
    from app.wecom_client import _plain_text_cell_value

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--expected-count', type=int)
    parser.add_argument('--output-dir', default='/audit-output')
    args = parser.parse_args()
    if args.apply and (args.expected_count is None or args.expected_count < 0):
        parser.error('--apply requires nonnegative --expected-count')
    config = next(c for c in load_configs() if c.table == 'intelligence_runs')
    with connect() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            if args.apply:
                cur.execute("SELECT pg_try_advisory_xact_lock(hashtext('utide-intelligence:sync')::bigint) AS locked")
                if not cur.fetchone()['locked']:
                    raise ValueError('Synchronizer busy; no changes applied')
            else:
                cur.execute('SET TRANSACTION READ ONLY')
            # Re-read live CRM; do not trust the old exported report for writes.
            columns = (*KEYS, 'run_code')
            remote = [dict(record_id=r['record_id'], **{
                c: _plain_text_cell_value(r['values'].get(config.fields[c])) for c in columns})
                for r in remote_records(config, field_ids={config.fields[c] for c in columns})]
            cur.execute('SELECT * FROM public.intelligence_runs' + (' FOR UPDATE' if args.apply else ''))
            local = cur.fetchall()
            for row in local:
                for column in KEYS[2:]:
                    value = row[column]
                    if value is not None:
                        if value.tzinfo is None:
                            raise ValueError('Naive database timestamp')
                        row[column] = value.astimezone(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d %H:%M:%S')
            plan = link_plan(audit(local, remote))
            if args.apply and len(plan) != args.expected_count:
                raise ValueError(f'Expected {args.expected_count} candidates; found {len(plan)}; no changes applied')
            out = Path(args.output_dir)
            out.mkdir(parents=True, exist_ok=True)
            path = out / ('run-links-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.json')
            with path.open('x', encoding='utf-8') as f:
                json.dump(dict(mode='plan_before_apply' if args.apply else 'preview', links=plan), f, indent=2)
            if args.apply:
                for link in plan:
                    cur.execute("""
                        UPDATE public.intelligence_runs
                        SET wecom_record_id = %s, sync_status = 'pending', sync_error = NULL
                        WHERE id = %s AND run_code = %s
                          AND (wecom_record_id IS NULL OR wecom_record_id = '')
                          AND sync_create_attempted_at IS NULL
                          AND run_status IN ('success', 'failed')
                          AND NOT EXISTS (
                            SELECT 1 FROM public.intelligence_runs other
                            WHERE other.wecom_record_id = %s AND other.id <> %s
                          ) RETURNING id
                    """, (link['record_id'], link['id'], link['code'], link['record_id'], link['id']))
                    if cur.fetchone() is None:
                        raise ValueError('Link changed; transaction rolled back')
        if args.apply:
            conn.commit()
        else:
            conn.rollback()
    print(json.dumps(dict(mode='applied' if args.apply else 'preview', count=len(plan),
                          database_writes=len(plan) if args.apply else 0, crm_writes=0,
                          plan=str(path))))


if __name__ == '__main__':
    main()
