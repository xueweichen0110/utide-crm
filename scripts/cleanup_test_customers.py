#!/usr/bin/env python3
"""清理测试客户：先迁出智能表格记录，再按外键顺序删 PG。

默认 dry-run，只打印不动手。必须显式给出范围（--ids 或 --name-prefix），
不支持通配全删。

用法：
  # 1 预演（默认，安全）
  python3 cleanup_test_customers.py --ids 174

  # 2 预演，按公司名前缀
  python3 cleanup_test_customers.py --name-prefix SSG-

  # 3 真删（PG + 智能表格），必须带 --yes
  python3 cleanup_test_customers.py --ids 174 --apply --yes \
      --smartsheet --crm-doc-id <docid> --crm-sheet-id <sheetid>

  # 4 只删 PG，表格留残留（不推荐，会留僵尸行）
  python3 cleanup_test_customers.py --ids 174 --apply --yes

注意：
- 智能表格删除不可逆，且必须知道 doc_id / sheet_id；不给就用不了 --smartsheet。
- 子表按 sales_activities → opportunities → contacts → customers 顺序删，
  customers 上是 ON DELETE RESTRICT，顺序反了会报错——这是保护，不要绕过。
- crm_operation_previews / crm_intake_batches / resource_access_audit 一律保留。
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

if os.path.isdir('/app') and '/app' not in sys.path:
    sys.path.insert(0, '/app')

from psycopg.rows import dict_row  # noqa: E402
from app.db import get_connection  # noqa: E402

# 删除顺序：先叶子表。sales_activities 同时引用 opportunities 和 contacts。
CHILD_TABLES = (
    ('sales_activities', 'customer_id'),
    ('opportunities', 'customer_id'),
    ('contacts', 'customer_id'),
)
PROTECTED = ('crm_operation_previews', 'crm_intake_batches', 'resource_access_audit')
MAX_RECORDS_PER_CALL = 500


def parse_ids(raw):
    if not raw:
        return []
    result = []
    for part in raw.replace(' ', '').split(','):
        if not part:
            continue
        if not part.isdigit():
            raise SystemExit('--ids 只接受数字，用逗号分隔。收到：%r' % part)
        result.append(int(part))
    return result


def load_targets(cur, ids, prefix):
    columns = {row['column_name'] for row in _query(cur,
        "SELECT column_name FROM information_schema.columns WHERE table_name='customers'")}
    select = ['id', 'customer_name', 'wecom_record_id', 'sync_status']
    for optional in ('customer_code', 'salesperson_userid', 'salesperson_name', 'created_at'):
        if optional in columns:
            select.append(optional)
    sql = 'SELECT %s FROM customers WHERE ' % ', '.join(select)
    if ids:
        cur.execute(sql + 'id = ANY(%s) ORDER BY id', (ids,))
    else:
        cur.execute(sql + "customer_name ILIKE %s ORDER BY id", ('%' + prefix + '%',))
    return [dict(row) for row in cur.fetchall()]


def _query(cur, sql, params=None):
    cur.execute(sql, params or ())
    return cur.fetchall()


def child_counts(cur, customer_ids):
    counts = {}
    for table, column in CHILD_TABLES:
        cur.execute('SELECT count(*) AS n FROM %s WHERE %s = ANY(%%s)' % (table, column), (customer_ids,))
        counts[table] = int(cur.fetchone()['n'])
    return counts


def collect_record_ids(cur, customer_ids):
    """四张表的 wecom_record_id 一起收，表格那边按 record_id 删。"""
    records = []
    for table, column in CHILD_TABLES:
        cur.execute('SELECT id, wecom_record_id FROM %s WHERE %s = ANY(%%s) AND wecom_record_id IS NOT NULL'
                    % (table, column), (customer_ids,))
        for row in cur.fetchall():
            records.append({'table': table, 'id': row['id'], 'record_id': row['wecom_record_id']})
    cur.execute('SELECT id, wecom_record_id FROM customers WHERE id = ANY(%s) AND wecom_record_id IS NOT NULL',
                (customer_ids,))
    for row in cur.fetchall():
        records.append({'table': 'customers', 'id': row['id'], 'record_id': row['wecom_record_id']})
    return records


def backup(cur, targets, counts, records):
    root = Path(os.getenv('CLEANUP_BACKUP_ROOT', '/root/utide-backups'))
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    folder = root / ('cleanup-customers-' + stamp)
    folder.mkdir(parents=True, exist_ok=True)
    payload = {'created_at': stamp, 'customers': targets, 'child_counts': counts, 'smartsheet_records': records}
    path = folder / 'targets.json'
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    return path


def delete_smartsheet(records, doc_id, sheet_id):
    if not records:
        print('  表格：没有 wecom_record_id，跳过')
        return 0
    if not doc_id or not sheet_id:
        raise SystemExit('--smartsheet 需要 --crm-doc-id 和 --crm-sheet-id（或环境变量 UTIDE_CRM_DOC_ID/UTIDE_CRM_SHEET_ID）')
    from app.wecom_client import delete_smartsheet_records
    auth = {
        'corp_id': os.getenv('WECOM_CORP_ID'),
        'corp_secret': os.getenv('WECOM_SMARTSHEET_CORP_SECRET'),
        'doc_id': doc_id,
        'sheet_id': sheet_id,
    }
    if not all(auth.values()):
        raise SystemExit('缺少 WECOM_CORP_ID / WECOM_SMARTSHEET_CORP_SECRET')
    record_ids = [r['record_id'] for r in records]
    deleted = 0
    for start in range(0, len(record_ids), MAX_RECORDS_PER_CALL):
        batch = record_ids[start:start + MAX_RECORDS_PER_CALL]
        delete_smartsheet_records(record_ids=batch, **auth)
        deleted += len(batch)
        print('  表格：已删 %d/%d' % (deleted, len(record_ids)))
    return deleted


def main():
    parser = argparse.ArgumentParser(description='清理测试客户（默认 dry-run）')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--ids', help='客户 id，逗号分隔，例如 174,175')
    group.add_argument('--name-prefix', help='公司名前缀，例如 SSG-')
    parser.add_argument('--apply', action='store_true', help='真正执行删除；默认只预演')
    parser.add_argument('--yes', action='store_true', help='跳过交互确认（非交互环境必须）')
    parser.add_argument('--smartsheet', action='store_true', help='同时删除企微智能表格记录（不可逆）')
    parser.add_argument('--crm-doc-id', default=os.getenv('UTIDE_CRM_DOC_ID'))
    parser.add_argument('--crm-sheet-id', default=os.getenv('UTIDE_CRM_SHEET_ID'))
    parser.add_argument('--force-risk', action='store_true', help='存在跟进记录（sales_activities）时仍继续')
    args = parser.parse_args()

    ids = parse_ids(args.ids)
    if args.name_prefix is not None and len(args.name_prefix.strip()) < 3:
        raise SystemExit('--name-prefix 至少 3 个字符，避免误删。收到：%r' % args.name_prefix)
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            targets = load_targets(cur, ids, args.name_prefix)
            if not targets:
                print('没有匹配的客户，退出。')
                if ids:
                    print('提示：--ids 里的这些 id 在 customers 表中不存在：%s' % ids)
                return 0
            if ids:
                missing = sorted(set(ids) - {t['id'] for t in targets})
                if missing:
                    print('注意：以下 id 不存在，已跳过：%s' % missing)
            customer_ids = [t['id'] for t in targets]
            counts = child_counts(cur, customer_ids)
            records = collect_record_ids(cur, customer_ids)

            print('== 候选 %d 家' % len(targets))
            for t in targets:
                print('  %-6s %-42s code=%-12s sync=%-8s record=%s' % (
                    t['id'], (t.get('customer_name') or '')[:42], t.get('customer_code') or '-',
                    t.get('sync_status') or '-', t.get('wecom_record_id') or '-'))
            print('== 子表：' + '  '.join('%s=%d' % (k, v) for k, v in counts.items()))
            print('== 表格记录：%d 条' % len(records))
            for r in records:
                print('  %s id=%s record=%s' % (r['table'], r['id'], r['record_id']))

            if not args.apply:
                print('\n预演结束，未改动任何数据。加 --apply --yes 才会执行。')
                return 0

            if counts['sales_activities'] and not args.force_risk:
                print('\n发现 %d 条 sales_activities（销售跟进记录），说明这批客户已被跟进过。' % counts['sales_activities'])
                print('确认要一并删除请加 --force-risk。')
                return 2

            if not args.yes:
                print('\n非预演模式需要 --yes 明确确认。')
                return 2

            path = backup(cur, targets, counts, records)
            print('\n== 已备份清单：%s' % path)

            if args.smartsheet:
                print('== 删除智能表格记录（不可逆）')
                try:
                    delete_smartsheet(records, args.crm_doc_id, args.crm_sheet_id)
                except Exception as error:
                    print('  表格删除失败：%s: %s' % (type(error).__name__, str(error)[:200]))
                    print('  PG 未删除（事务已回滚）。record_id 清单在：%s' % path)
                    print('  修好配置后用同一 --ids 重跑即可；已删掉的记录重复删不会产生额外影响。')
                    return 3
            else:
                print('== 跳过智能表格删除（按约定由人工在企微里删）；表格中待删 %d 行：' % len(records))
                for r in records:
                    print('   %-16s record=%s' % (r['table'], r['record_id']))

            print('== 删除 PG 子表')
            for table, column in CHILD_TABLES:
                cur.execute('DELETE FROM %s WHERE %s = ANY(%%s)' % (table, column), (customer_ids,))
                print('  %-16s 删除 %d 行' % (table, cur.rowcount))

            cur.execute('DELETE FROM customers WHERE id = ANY(%s)', (customer_ids,))
            print('  %-16s 删除 %d 行' % ('customers', cur.rowcount))
        conn.commit()

    print('\n完成。审计表已保留：%s' % ', '.join(PROTECTED))
    return 0


raise SystemExit(main())
