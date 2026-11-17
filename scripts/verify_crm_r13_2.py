#!/usr/bin/env python3
"""r13-2 测试库只读核对（2026-11-04）。

按脚本内置的六个公司名（与 accept_crm_r13_2.py 一致）查落表与归属，
只做 SELECT，不写任何业务表。

用法（容器内，cwd=/app）：
    python3 verify_crm_r13_2.py
    python3 verify_crm_r13_2.py --customer-id 12
"""
import argparse
import os
import sys

NAMES = [
    'Alphaville Trading Co',
    'Brightwater Laboratories',
    'Cobalt Nutrition Systems',
    'Dunmore Analytical',
    'Eastgate Pharma',
    'Foxglove Foods',
    'Granite Peak Supplements',
    'Harborline Biotech',
]


def connect():
    try:
        from app.db import get_connection
        return get_connection()
    except Exception:
        import psycopg
        from psycopg.rows import dict_row
        return psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row)


def q(cur, sql, args=()):
    cur.execute(sql, args)
    return [dict(r) for r in cur.fetchall()]


def show(title, rows):
    print('\n== %s ==' % title)
    if not rows:
        print('  (0 行)')
        return
    for r in rows:
        print('  ' + ' | '.join('%s=%s' % (k, v) for k, v in r.items()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--customer-id', type=int, default=None)
    a = ap.parse_args()

    with connect() as conn:
        with conn.cursor() as cur:
            conn.read_only = True
            cur.execute('SET TRANSACTION READ ONLY')
            customers = q(cur, """SELECT id,customer_name,salesperson_userid,salesperson_name,
                                         customer_code,sync_status,created_at
                                  FROM customers WHERE customer_name=ANY(%s) ORDER BY id""", (NAMES,))
            leads = q(cur, """SELECT l.id,l.company_name,l.salesperson_userid,lc.contact_name,lc.email,l.created_at
                              FROM leads l LEFT JOIN lead_contacts lc ON lc.lead_id=l.id
                              WHERE l.company_name=ANY(%s) ORDER BY l.id""", (NAMES,))
            cands = q(cur, """SELECT id,customer_name,source,created_at
                              FROM customer_candidates WHERE customer_name=ANY(%s) ORDER BY id""", (NAMES,))
            contacts = q(cur, """SELECT c.id,c.contact_name,c.email,c.phone,c.customer_id,
                                        cu.customer_name,cu.salesperson_userid
                                 FROM contacts c JOIN customers cu ON cu.id=c.customer_id
                                 WHERE cu.customer_name=ANY(%s) ORDER BY c.id""", (NAMES,))
            leak = q(cur, """SELECT cc.id,cc.customer_name,
                                    (SELECT count(*) FROM leads l WHERE l.name_key=cc.customer_name) AS leaked_lead,
                                    (SELECT count(*) FROM customers cu WHERE cu.customer_name=cc.customer_name) AS leaked_customer
                             FROM customer_candidates cc WHERE cc.customer_name=ANY(%s) ORDER BY cc.id""", (NAMES,))

            show('customers', customers)
            show('leads（含 lead_contacts）', leads)
            show('customer_candidates', cands)
            show('contacts（本套客户的联系人）', contacts)
            show('候选池交叉污染', leak)

            failed = []
            for row in leak:
                if row['leaked_lead'] or row['leaked_customer']:
                    failed.append('候选 %s 同时出现在 leads/customers' % row['customer_name'])
            for c in contacts:
                if c['customer_id'] is None:
                    failed.append('联系人 %s 未挂客户' % c['id'])
            names = [c['customer_name'] for c in customers]
            for c in contacts:
                if c['customer_name'] not in names:
                    failed.append('联系人 %s 挂到了非本套客户 %s' % (c['id'], c['customer_name']))

            if a.customer_id:
                acts = q(cur, """SELECT a.id,a.customer_id,a.contact_id,c.customer_id AS contact_customer_id
                                 FROM sales_activities a LEFT JOIN contacts c ON c.id=a.contact_id
                                 WHERE a.customer_id=%s ORDER BY a.id""", (a.customer_id,))
                show('activities(customer_id=%s)' % a.customer_id, acts)
                for r in acts:
                    if r['contact_id'] is not None and r['contact_customer_id'] != r['customer_id']:
                        failed.append('活动 %s 的联系人属于客户 %s，与活动客户 %s 不一致'
                                      % (r['id'], r['contact_customer_id'], r['customer_id']))
                opps = q(cur, """SELECT id,product_name,status,contact_id FROM opportunities
                                 WHERE customer_id=%s ORDER BY id""", (a.customer_id,))
                show('opportunities(customer_id=%s)' % a.customer_id, opps)

    print('\n== 结论 ==')
    if failed:
        print('  FAIL（%d）' % len(failed))
        for f in failed:
            print('   - ' + f)
        return 1
    print('  PASS：本套数据未发现交叉污染或错挂')
    print('  注意：本脚本只核对落表与归属，不判定接口文案、同步状态和幂等。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
