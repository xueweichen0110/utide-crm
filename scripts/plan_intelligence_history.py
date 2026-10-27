"""Offline review plan from a run audit JSON. No DB/network imports or delete mode."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

KEYS = ('product_name', 'source_name', 'run_started_at', 'run_finished_at')


def identity(row):
    return tuple(str(row.get(k) or '').strip() for k in KEYS)


def plan(entries):
    duplicates, unmatched, other = [], [], []
    seen = set()
    for entry in entries:
        remote = entry['remote']
        rid = remote['record_id']
        if not rid or rid in seen:
            raise ValueError('Missing or repeated remote record ID')
        seen.add(rid)
        if entry['category'] != 'duplicate_identity_verified':
            (unmatched if entry['category'] == 'no_exact_match' else other).append(entry)
            continue
        target, local = entry['linked_target'], entry['local_candidates']
        if len(local) != 1:
            raise ValueError('Expected one local candidate')
        local = local[0]
        if (not all(identity(remote)) or identity(remote) != identity(target)
                or identity(target) != identity(local) or remote.get('run_code')
                or not local.get('run_code') or target.get('run_code') != local['run_code']
                or target['record_id'] != local.get('wecom_record_id') or target['record_id'] == rid):
            raise ValueError('Audit duplicate evidence inconsistent; no plan produced')
        # Preserve any nonempty candidate content that differs from the keeper.
        differences = [k for k, v in remote.items() if k not in ('record_id', 'run_code')
                       and v not in (None, '') and v != target.get(k)]
        duplicates.append(dict(candidate_record_id=rid, keep_record_id=target['record_id'],
                               run_code=local['run_code'], local_id=local['id'],
                               **{k: remote.get(k, '') for k in KEYS}, review_fields=differences))
    return dict(duplicate_candidates=duplicates, unmatched_preserve=unmatched, other_review=other)


def csv_value(value):
    text = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str('' if value is None else value)
    return "'" + text if text.lstrip().startswith(('=', '+', '-', '@')) or text.startswith(('\t', '\r', '\n')) else text


def write_csv(path, rows, columns):
    with path.open('x', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: csv_value(row.get(k)) for k in columns})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', required=True)
    args = parser.parse_args()
    source = Path(args.report)
    raw = source.read_bytes()
    report = json.loads(raw)
    entries = report['evidence']
    if report['summary']['unlinked_without_code'] != len(entries):
        raise ValueError('Audit count disagrees with evidence')
    result = plan(entries)
    out = source.parent / ('history-plan-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    out.mkdir()
    duplicates = result['duplicate_candidates']
    summary = dict(mode='offline_plan_only', duplicate_candidates=len(duplicates),
                   duplicate_candidates_with_content_differences=sum(bool(r['review_fields']) for r in duplicates),
                   unmatched_preserved=len(result['unmatched_preserve']), other_review=len(result['other_review']),
                   source_sha256=hashlib.sha256(raw).hexdigest(), crm_writes=0, database_writes=0,
                   note='Plan only; not deletion authorization. Custom/unmapped fields, comments and attachments were not audited.')
    periods = Counter()
    sources = Counter()
    for entry in result['unmatched_preserve']:
        row = entry['remote']
        periods[str(row.get('run_started_at') or 'missing')[:7]] += 1
        sources[row.get('source_name') or 'missing'] += 1
    summary['unmatched_by_month'] = dict(sorted(periods.items()))
    summary['unmatched_by_source'] = dict(sources)
    write_csv(out / 'duplicate-candidates.csv', duplicates,
              ('candidate_record_id', 'keep_record_id', 'run_code', 'local_id', *KEYS, 'review_fields'))
    unmatched = [dict(e['remote'], same_start_candidates=e.get('same_start_candidates', []))
                 for e in result['unmatched_preserve']]
    write_csv(out / 'unmatched-preserve.csv', unmatched,
              ('record_id', *KEYS, 'run_status', 'error_message', 'same_start_candidates'))
    with (out / 'plan.json').open('x', encoding='utf-8') as f:
        json.dump(dict(summary=summary, plan=result, original_evidence=entries), f,
                  ensure_ascii=False, indent=2)
    print(json.dumps(dict(summary, output_directory=str(out)), ensure_ascii=False))


if __name__ == '__main__':
    main()
