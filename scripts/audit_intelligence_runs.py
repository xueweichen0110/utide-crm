"""Read-only historical CRM run audit. Exports evidence; never modifies CRM or DB."""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

KEYS = ('product_name', 'source_name', 'run_started_at', 'run_finished_at')


def key(row):
    return tuple(str(row.get(c) or '').strip() for c in KEYS)


def audit(local, remote):
    by_key, by_start, remote_keys, owners = (defaultdict(list) for _ in range(4))
    remote_ids = {}
    for r in local:
        by_key[key(r)].append(r)
        by_start[key(r)[:3]].append(r)
        if r.get('wecom_record_id'):
            owners[r['wecom_record_id']].append(r)
    for r in remote:
        if r['record_id'] in remote_ids:
            raise ValueError('Duplicate remote record ID in scan')
        remote_ids[r['record_id']] = r
        remote_keys[key(r)].append(r)
    result = []
    for r in remote:
        if r.get('run_code') or r['record_id'] in owners:
            continue
        k = key(r)
        matches = by_key[k]
        entry = dict(remote=r, local_candidates=matches)
        if not all(k[:3]):
            category = 'missing_identity_fields'
        elif not matches:
            category = 'no_exact_match'
            entry['same_start_candidates'] = by_start[k[:3]]
        elif len(matches) != 1:
            category = 'local_key_conflict'
        else:
            match = matches[0]
            target_id = match.get('wecom_record_id')
            if target_id:
                target = remote_ids.get(target_id)
                entry['linked_target'] = target
                if not target:
                    category = 'linked_target_missing'
                elif (key(target) != k or not match.get('run_code')
                      or target.get('run_code') != match['run_code']
                      or len(owners[target_id]) != 1):
                    category = 'linked_target_conflict'
                else:
                    category = 'duplicate_identity_verified'
            elif len(remote_keys[k]) != 1:
                category = 'remote_key_conflict'
            elif not match.get('run_code'):
                category = 'missing_local_code'
            else:
                category = 'link_candidate'
        entry['category'] = category
        result.append(entry)
    return result


def main():
    from psycopg.rows import dict_row
    from app.intelligence.runtime import connect
    from app.intelligence.crm_sync import load_configs, remote_records
    from app.wecom_client import _plain_text_cell_value

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', default='/audit-output')
    args = parser.parse_args()
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    config = next(c for c in load_configs() if c.table == 'intelligence_runs')
    # Preserve all configured cells as evidence, including metrics and error text.
    remote = []
    for row in remote_records(config, field_ids=set(config.fields.values())):
        remote.append(dict(record_id=row['record_id'], **{
            c: _plain_text_cell_value(row['values'].get(fid))
            for c, fid in config.fields.items()}))
    with connect() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SET TRANSACTION READ ONLY')
            cur.execute('SELECT * FROM public.intelligence_runs')
            local = cur.fetchall()
        conn.rollback()
    for row in local:
        for column in KEYS[2:]:
            value = row[column]
            if value is not None:
                if value.tzinfo is None:
                    raise ValueError('Naive database timestamp; cannot assume timezone')
                row[column] = value.astimezone(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d %H:%M:%S')
    entries = audit(local, remote)
    summary = dict(mode='read_only', database_rows=len(local), remote_rows=len(remote),
                   unlinked_without_code=len(entries), categories=dict(Counter(e['category'] for e in entries)),
                   database_writes=0, crm_writes=0,
                   note='Identity comparisons use Beijing time truncated to seconds. No deletion approval implied.')
    name = datetime.now().strftime('runs-audit-%Y%m%d-%H%M%S-%f')
    report = out / (name + '.json')
    # Exclusive creation protects previous reports; json default preserves other DB timestamps.
    with report.open('x', encoding='utf-8') as f:
        json.dump(dict(summary=summary, evidence=entries), f, ensure_ascii=False, indent=2, default=str)
    print(json.dumps(dict(summary, report=str(report)), ensure_ascii=False))


if __name__ == '__main__':
    main()
