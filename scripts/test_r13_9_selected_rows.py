#!/usr/bin/env python3
"""r13-9 选行续办验收：只确认选中的行，未选中的行必须保持未写。

用法（容器内 /app 下执行）：
    python3 test_r13_9_selected_rows.py              # 干跑：只预览，看三行 review_state
    python3 test_r13_9_selected_rows.py --apply --yes  # 真写：选行确认 → 续办 → 再确认
    python3 test_r13_9_selected_rows.py --reset        # 清理本脚本造的数据

判定口径只看 PG：选中行真的落表、未选中行 result 仍为 None 且 PG 里查不到。
"""
import argparse
import sys
import uuid

COMPANIES = [
    ('Ironwood Bioscience', 'Ada Lin', 'ada@ironwoodbio.com'),
    ('Juniper Lane Nutrition', 'Ben Cruz', 'ben@juniperlane.com'),
    ('Kestrel Peak Labs', 'Cara Diaz', 'cara@kestrelpeak.com'),
]
REQUEST_ID = 'acc-r13-9-rows'


def rows():
    return [{'destination': 'customer',
             'customer': {'customer_name': name, 'country_region': 'United States'},
             'contact': {'contact_name': who, 'email': mail}}
            for name, who, mail in COMPANIES]


def names():
    return [name for name, _, _ in COMPANIES]


def reset(cur):
    cur.execute('SELECT id FROM customers WHERE customer_name = ANY(%s)', (names(),))
    ids = [r[0] for r in cur.fetchall()]
    if ids:
        cur.execute('DELETE FROM contacts WHERE customer_id = ANY(%s)', (ids,))
        cur.execute('DELETE FROM customers WHERE id = ANY(%s)', (ids,))
    print('清理 customers/contacts：%d 行' % len(ids))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--yes', action='store_true')
    ap.add_argument('--reset', action='store_true')
    a = ap.parse_args()
    if a.apply and not a.yes:
        sys.exit('真写需要同时给 --apply --yes')

    from app.db import get_connection
    from app.access_control import load_principal
    from app.crm.batch import BatchPreview, BatchService

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute('SELECT current_database()')
        db = cur.fetchone()[0]
    print('数据库：%s ｜模式：%s' % (db, '真写' if a.apply else '干跑'))
    if 'test' not in db:
        sys.exit(2)

    if a.reset:
        with get_connection() as conn, conn.cursor() as cur:
            reset(cur)
        if not a.apply:
            return 0

    p = load_principal('nep')
    svc = BatchService()

    state = svc.preview(p, BatchPreview(request_key=uuid.uuid4(), items=rows()))
    batch = state['batch_id']
    scope = state['scope_hash']
    print('批次 %s state=%s' % (batch, state['state']))
    bad = []
    for item in state['items']:
        print('  行%d review_state=%s result=%s' % (item['row'], item['review_state'], item['result']))
        if item['review_state'] != 'ok':
            bad.append(item['row'])
    if bad:
        print('预览不干净（行 %s 不是 ok），先解决再谈选行' % bad)

    if not a.apply:
        print('干跑结束。三行 review_state 都是 ok 才继续。')
        return 0
    if bad:
        return 2

    def snapshot():
        """返回 [(row, result, approved)]，用于判断哪些行被写了。"""
        st = svc.status(p, batch)
        return [(i['row'], i['result'], i.get('approved')) for i in st['items']]

    def pg_names():
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute('SELECT customer_name FROM customers WHERE customer_name = ANY(%s) ORDER BY 1',
                        (names(),))
            return [r[0] for r in cur.fetchall()]

    # ---- 1. 选行确认：只确认第 1 行 ----
    svc.handle(p, 'confirm', batch, REQUEST_ID, expected_scope_hash=scope, selected_rows=[1])
    after1 = snapshot()
    written1 = [r for r, res, _ in after1 if res is not None]
    print('\n[选 1 行后] 已写行=%s' % written1)
    for r, res, ok in after1:
        print('  行%d approved=%s result=%s' % (r, ok, (res or {}).get('status')))
    db1 = pg_names()
    print('  PG 客户：%s' % db1)
    print('  判定 只写第1行：%s' % ('PASS' if written1 == [1] and db1 == [COMPANIES[0][0]] else 'FAIL'))

    # 未选中行必须仍是 result=None（这是 r13-9 修复的核心）
    untouched = all(res is None for r, res, _ in after1 if r != 1)
    print('  判定 未选中行未写：%s' % ('PASS' if untouched else 'FAIL'))

    # ---- 2. 续办：只确认第 2 行 ----
    svc.handle(p, 'confirm', batch, REQUEST_ID + '-2', expected_scope_hash=scope, selected_rows=[2])
    after2 = snapshot()
    written2 = [r for r, res, _ in after2 if res is not None]
    db2 = pg_names()
    print('\n[续办第 2 行后] 已写行=%s ｜ PG=%s' % (written2, db2))
    print('  判定 累加而非重放：%s' % ('PASS' if written2 == [1, 2] else 'FAIL'))

    # ---- 3. 第 3 行仍未写 ----
    print('  判定 第3行仍待办：%s' % ('PASS' if all(res is None for r, res, _ in after2 if r == 3) else 'FAIL'))

    # ---- 4. 整批收尾 ----
    svc.handle(p, 'confirm', batch, REQUEST_ID + '-3', expected_scope_hash=scope, selected_rows=[3])
    after3 = snapshot()
    written3 = [r for r, res, _ in after3 if res is not None]
    print('\n[收尾] 已写行=%s ｜ PG=%s' % (written3, pg_names()))
    print('  判定 三行齐全：%s' % ('PASS' if written3 == [1, 2, 3] else 'FAIL'))

    # ---- 5. 反例：不带 scope_hash 选行必须被拒 ----
    try:
        svc.handle(p, 'confirm', batch, REQUEST_ID + '-bad', selected_rows=[1])
        print('\n判定 无 scope_hash 选行被拒：FAIL（未拦住）')
    except Exception as error:
        print('\n判定 无 scope_hash 选行被拒：PASS（%s）' % error)
    return 0


if __name__ == '__main__':
    sys.exit(main())
