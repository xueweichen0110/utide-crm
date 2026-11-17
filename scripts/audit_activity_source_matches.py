"""Read-only ACT matching audit. Supply an explicitly verified source-customer to PG-ID map."""
import argparse
import json
import re
from pathlib import Path


def normalize(value):
    return re.sub(r'\s+', '', str(value or '')).casefold()


def classify(source, activities):
    matches = []
    for row in activities:
        text = normalize((row.get('raw_text') or '') + '\n' + (row.get('notes') or ''))
        # An ACT number must be bounded to avoid ACT-001 matching ACT-0010.
        explicit = bool(re.search(r'(?<![A-Za-z0-9-])' + re.escape(source['act_id']) + r'(?![A-Za-z0-9-])',
                                  (row.get('raw_text') or '') + '\n' + (row.get('notes') or '')))
        summary = normalize(source.get('summary'))
        feedback = normalize(source.get('feedback'))
        content = bool(summary and len(summary) >= 8 and summary in text
                       and feedback and len(feedback) >= 8 and feedback in text)
        if explicit or content:
            matches.append({'activity_id': row['id'], 'evidence': 'source_id' if explicit else 'summary_and_feedback'})
    return {'state': 'unique' if len(matches) == 1 else 'ambiguous' if matches else 'missing_or_unproven',
            'matches': matches}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--customer-map', type=Path, required=True)
    args = parser.parse_args()
    source = json.loads(args.source.read_text(encoding='utf-8-sig'))
    mapping = json.loads(args.customer_map.read_text(encoding='utf-8-sig'))
    if len(source) > 100 or any(type(i) is not int or i <= 0 for i in mapping.values()):
        raise ValueError('Invalid bounded source/map')
    from app.db import get_connection
    from psycopg.rows import dict_row
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION READ ONLY')
        cur.execute("""SELECT id,customer_id,activity_date,raw_text,notes
                       FROM sales_activities WHERE customer_id=ANY(%s)
                       ORDER BY id LIMIT 1001""", (list(set(mapping.values())),))
        rows = cur.fetchall()
        if len(rows) > 1000:
            raise ValueError('Activity scope exceeds 1000')
    reports = []
    for item in source:
        cid = mapping.get(item['customer_code'])
        result = classify(item, [r for r in rows if r['customer_id'] == cid]) if cid else {'state': 'customer_unmapped', 'matches': []}
        reports.append({**{k:item[k] for k in ('act_id','customer_code')}, 'customer_id':cid, **result})
    # No two source activities may silently select the same stored activity.
    ids = [r['matches'][0]['activity_id'] for r in reports if r['state']=='unique']
    for result in reports:
        if result['state']=='unique' and ids.count(result['matches'][0]['activity_id']) > 1:
            result['state']='cross_source_collision'
    print(json.dumps(reports,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
