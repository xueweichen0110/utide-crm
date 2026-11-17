#!/usr/bin/env python3
"""r13-2 测试 API 单人验收（A 三表分流 / C 单条回归 / B 客户改派）。

单人模式：只用一个账号（默认 nep），通过切换它自己的权限档覆盖全部用例。
改派目标销售（--target）不需要登录，只要求 agent_users 里有映射。

公司名刻意互不相似、邮箱域名也刻意互不相同：
guard_customer_intake 的匹配是「公司名 LIKE」+「完整邮箱」+「邮箱域名 in (host, email_host)」
三维度，任一维度撞上都会报 identity_conflict 或 duplicate，把用例拦在查重上，测不到落表。

权限档（脚本自检，不符的组 SKIP 并打印切换命令）：
    P0  read_own + write_own            A1-A4, A5b, C, B2-2
    P1  再加 admin                       A5a, B1, B3, B4, B5
    P2  撤 admin、加 read_all            B2-1

用法（容器内，cwd=/app）：
    python3 accept_crm_r13_2.py --only A,A5b,C,B2-2 --apply --yes
    python3 accept_crm_r13_2.py --only A5a,B1,B3,B4,B5 --apply --yes
    python3 accept_crm_r13_2.py --only B2-1 --apply --yes
    python3 accept_crm_r13_2.py --reset ...  # 先清理上一轮验收数据
"""
import argparse
import sys
import uuid

# 六个互不相似的公司名，避免相似度查重把用例拦掉。
NAMES = {
    'candidate': 'Alphaville Trading Co',
    'lead': 'Brightwater Laboratories',
    'customer': 'Cobalt Nutrition Systems',
    'm_candidate': 'Dunmore Analytical',
    'm_lead': 'Eastgate Pharma',
    'm_customer': 'Foxglove Foods',
    'admin_owner': 'Granite Peak Supplements',
    'denied': 'Harborline Biotech',
}
LEGACY_PREFIX = 'ZZTEST-1104-%'   # 上一轮旧数据，--reset 时一并清掉
DEFAULT_AS = 'nep'
DEFAULT_TARGET = 'QiGang'

RESULTS = []


def rec(case, verdict, detail=''):
    RESULTS.append((case, verdict, detail))
    print('  [%s] %s %s' % (verdict, case, detail))


def section(name):
    print('\n=== %s ===' % name)


def brief(obj, keys):
    if not isinstance(obj, dict):
        return str(obj)[:200]
    return ', '.join('%s=%s' % (k, obj.get(k)) for k in keys if obj.get(k) is not None)


def run(fn):
    try:
        return fn(), None
    except Exception as error:  # noqa: BLE001 - 验收要把错误当证据
        return None, error


def err_text(error):
    code = getattr(error, 'status_code', None) or 400
    detail = getattr(error, 'detail', None) or str(error)
    return '%s %s' % (code, detail)


def expect_error(case, error, want_code, keywords):
    if error is None:
        return rec(case, 'FAIL', '未报错，可能已写入或未拦截')
    code = getattr(error, 'status_code', None) or 400
    text = str(getattr(error, 'detail', None) or error)
    if code != want_code:
        return rec(case, 'FAIL', '期望 %s，实际 %s' % (want_code, err_text(error)))
    missing = [k for k in keywords if k not in text]
    if missing:
        return rec(case, 'FAIL', '文案缺少 %s｜实际：%s' % (missing, text[:120]))
    rec(case, 'PASS', err_text(error)[:100])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--as', dest='actor', default=DEFAULT_AS)
    ap.add_argument('--target', default=DEFAULT_TARGET, help='改派目标销售（无需登录）')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--yes', action='store_true')
    ap.add_argument('--only', default='A,A5a,A5b,C,B1,B3,B4,B5,B2')
    ap.add_argument('--reset', action='store_true', help='先删除本套验收数据（需 --apply --yes）')
    ap.add_argument('--allow-non-test', action='store_true')
    a = ap.parse_args()
    target = a.target
    groups = {g.strip() for g in a.only.split(',') if g.strip()}
    all_names = list(NAMES.values())

    from app.access_control import load_principal
    from app.crm.operations import IntakePayload, IntakeService
    from app.crm.batch import BatchPreview, BatchService
    from app.db import get_connection

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute('SELECT current_database()')
        db = cur.fetchone()[0]
    print('数据库：%s' % db)
    if 'test' not in db.lower() and not a.allow_non_test:
        print('拒绝执行：库名不含 test。确认要跑请加 --allow-non-test。')
        return 2
    if a.apply and not a.yes:
        print('--apply 需要同时给 --yes。')
        return 2
    print('模式：%s ｜执行账号：%s ｜改派目标：%s' % ('真写' if a.apply else '干跑（只预览）', a.actor, target))

    if a.reset:
        if not (a.apply and a.yes):
            print('--reset 需要同时给 --apply --yes。')
            return 2
        with get_connection() as conn, conn.cursor() as cur:
            for sql, args in (
                ("DELETE FROM sales_activities WHERE customer_id IN (SELECT id FROM customers WHERE customer_name=ANY(%s) OR customer_name LIKE %s)", (all_names, LEGACY_PREFIX)),
                ("DELETE FROM opportunities WHERE customer_id IN (SELECT id FROM customers WHERE customer_name=ANY(%s) OR customer_name LIKE %s)", (all_names, LEGACY_PREFIX)),
                ("DELETE FROM contacts WHERE customer_id IN (SELECT id FROM customers WHERE customer_name=ANY(%s) OR customer_name LIKE %s)", (all_names, LEGACY_PREFIX)),
                ("DELETE FROM customers WHERE customer_name=ANY(%s) OR customer_name LIKE %s", (all_names, LEGACY_PREFIX)),
                ("DELETE FROM lead_contacts WHERE lead_id IN (SELECT id FROM leads WHERE company_name=ANY(%s) OR company_name LIKE %s)", (all_names, LEGACY_PREFIX)),
                ("DELETE FROM leads WHERE company_name=ANY(%s) OR company_name LIKE %s", (all_names, LEGACY_PREFIX)),
                ("DELETE FROM customer_candidates WHERE customer_name=ANY(%s) OR customer_name LIKE %s", (all_names, LEGACY_PREFIX)),
            ):
                cur.execute(sql, args)
                print('  清理 %-22s 删除 %s 行' % (sql.split()[2], cur.rowcount))
        print('已清理本套验收数据（含旧前缀 %s）' % LEGACY_PREFIX)

    p = load_principal(a.actor)
    scopes = {s for (r, s) in p.permissions if r == 'crm'}
    print('当前 crm 权限：%s' % (', '.join(sorted(scopes)) or '无'))

    def gate(name, need_admin=False, need_read_all=False, forbid_admin=False):
        if need_admin and 'admin' not in scopes:
            rec(name, 'SKIP', '需 admin｜切换：python3 manage_resource_access.py grant --userid %s --resource crm --scope admin' % a.actor)
            return False
        if forbid_admin and 'admin' in scopes:
            rec(name, 'SKIP', '需非 admin 档｜切换：python3 manage_resource_access.py revoke --userid %s --resource crm --scope admin' % a.actor)
            return False
        if need_read_all and 'read_all' not in scopes:
            rec(name, 'SKIP', '需 read_all 且非 admin｜revoke admin；grant --scope read_all')
            return False
        return True

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT display_name FROM agent_users WHERE crm_salesperson_userid=%s AND is_active", (target,))
        if not cur.fetchone():
            print('\n[阻塞] 目标销售 %s 在测试库没有可用映射。先建：' % target)
            print('  python3 manage_resource_access.py onboard-sales --userid %s --salesperson %s --display-name %s' % (target, target, target))
            return 2

    svc = IntakeService()
    ids = {}
    tokens = {}

    # 分轮执行时认回已存在的对象，否则改完权限单独跑 B 组会报“缺 A3 客户”。
    with get_connection() as conn, conn.cursor() as cur:
        for key, name in (('A3', NAMES['customer']), ('M-Cust', NAMES['m_customer']), ('Cust2', NAMES['admin_owner'])):
            cur.execute("SELECT id FROM customers WHERE customer_name=%s ORDER BY id LIMIT 1", (name,))
            row = cur.fetchone()
            if row:
                ids[key] = row[0]
                print('  续跑：%s 已存在 id=%s' % (name, row[0]))
        cur.execute("SELECT id FROM contacts WHERE LOWER(email)='li@cobaltnutrition.com' ORDER BY id LIMIT 1")
        row = cur.fetchone()
        if row:
            ids['A3-contact'] = row[0]

    def preview(case, raw):
        obj, error = run(lambda: svc.preview(p, IntakePayload.model_validate(raw)))
        if error is not None:
            rec(case + '/preview', 'FAIL', err_text(error)[:160])
            return None
        tokens[case] = obj['confirmation_token']
        pv = obj['preview']
        rec(case + '/preview', 'INFO', brief(pv, ['destination_label', 'destination_reason',
                                                  'owner_display_name', 'previous_owner']))
        return obj

    def confirm(case, include_company_only=False):
        if not a.apply:
            return rec(case + '/confirm', 'SKIP', '干跑未写入')
        if case not in tokens:
            return rec(case + '/confirm', 'FAIL', '无预览令牌')
        obj, error = run(lambda: svc.confirm(p, tokens[case], 'acc-' + uuid.uuid4().hex[:12],
                                             include_company_only=include_company_only))
        if error is not None:
            return rec(case + '/confirm', 'FAIL', err_text(error)[:160])
        rec(case + '/confirm', 'PASS',
            brief(obj, ['status', 'sync_status']) + ' objects=%s' % str(obj.get('objects'))[:150])
        return obj

    def q1(sql, args=()):
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchall()

    # ---------- A 三表分流 ----------
    if 'A' in groups:
        section('A 三表分流（账号 %s，需 write_own）' % a.actor)
        if gate('A组', forbid_admin=True):
            preview('A1-candidate', {'destination': 'candidate',
                    'customer': {'customer_name': NAMES['candidate'], 'country_region': 'US'}})
            confirm('A1-candidate')
            if a.apply:
                rows = q1("SELECT id,customer_name,source FROM customer_candidates WHERE customer_name=%s", (NAMES['candidate'],))
                rec('A1-pg', 'PASS' if len(rows) == 1 else 'FAIL', str(rows))
                nc = q1("SELECT count(*) FROM customers WHERE customer_name=%s", (NAMES['candidate'],))[0][0]
                nl = q1("SELECT count(*) FROM leads WHERE company_name=%s", (NAMES['candidate'],))[0][0]
                rec('A1-未漏建客户/线索', 'PASS' if (nc, nl) == (0, 0) else 'FAIL', 'customers=%s leads=%s' % (nc, nl))

            for case, extra in (('A1反-带联系人', {'contact': {'contact_name': '王五', 'email': 'wang@nowhere.test'}}),
                                ('A1反-带负责人', {'owner_salesperson_id': target}),
                                ('A1反-带活动', {'activity': {'raw_text': '电话沟通'}})):
                raw = {'destination': 'candidate', 'customer': {'customer_name': NAMES['candidate']}}
                raw.update(extra)
                _, error = run(lambda raw=raw: svc.preview(p, IntakePayload.model_validate(raw)))
                expect_error(case, error, 400, ['候选池'])

            preview('A2-lead', {'destination': 'lead',
                    'customer': {'customer_name': NAMES['lead'], 'country_region': 'US'},
                    'contact': {'contact_name': '张三', 'email': 'zhang@brightwaterlabs.com'}})
            confirm('A2-lead')
            if a.apply:
                # 线索联系人不在 leads 表，而在 lead_contacts。
                rows = q1("""SELECT l.id,l.company_name,l.salesperson_userid,lc.contact_name,lc.email
                             FROM leads l LEFT JOIN lead_contacts lc ON lc.lead_id=l.id
                             WHERE l.company_name=%s ORDER BY l.id,lc.id""", (NAMES['lead'],))
                ok = (bool(rows) and rows[0][2] == a.actor
                      and any(r[4] == 'zhang@brightwaterlabs.com' for r in rows))
                rec('A2-pg', 'PASS' if ok else 'FAIL', str(rows))
                n = q1("""SELECT count(*) FROM contacts c JOIN customers cu ON cu.id=c.customer_id
                          WHERE cu.customer_name=%s""", (NAMES['lead'],))[0][0]
                rec('A2-联系人未进contacts', 'PASS' if n == 0 else 'FAIL', '应为 0')

            _, error = run(lambda: svc.preview(p, IntakePayload.model_validate(
                {'destination': 'lead', 'customer': {'customer_name': NAMES['denied']},
                 'contact': {'contact_name': '无邮箱'}})))
            expect_error('A2反-缺邮箱', error, 400, ['邮箱'])

            preview('A3-customer', {'destination': 'customer',
                    'customer': {'customer_name': NAMES['customer'], 'country_region': 'US'},
                    'contact': {'contact_name': '李四', 'email': 'li@cobaltnutrition.com',
                                'phone': '+1-555-0100'}})
            result = confirm('A3-customer')
            if a.apply and result:
                objects = result.get('objects') or {}
                ids['A3'] = (objects.get('customer') or {}).get('id')
                ids['A3-contact'] = (objects.get('contact') or {}).get('id')
                row = q1("SELECT id,salesperson_userid,customer_code,sync_status FROM customers WHERE id=%s", (ids['A3'],))
                rec('A3-pg-客户', 'PASS' if row and row[0][1] == a.actor and row[0][3] == 'pending' else 'FAIL', str(row))
                row = q1("SELECT id,contact_name,email,customer_id FROM contacts WHERE id=%s", (ids['A3-contact'],))
                rec('A3-pg-联系人挂本行', 'PASS' if row and row[0][3] == ids['A3'] else 'FAIL', str(row))

            section('A4 混批（三家新公司，与 A1-A3 名字不相似）')
            items = [
                {'destination': 'candidate', 'customer': {'customer_name': NAMES['m_candidate'], 'country_region': 'US'}},
                {'destination': 'lead', 'customer': {'customer_name': NAMES['m_lead'], 'country_region': 'US'},
                 'contact': {'contact_name': '赵六', 'email': 'zhao@eastgatepharma.com'}},
                {'destination': 'customer', 'customer': {'customer_name': NAMES['m_customer'], 'country_region': 'US'},
                 'contact': {'contact_name': '钱七', 'email': 'qian@foxglovefoods.com'}},
            ]
            batch_id = str(uuid.uuid4())
            status, error = run(lambda: BatchService().preview(
                p, BatchPreview(request_key=uuid.UUID(batch_id), items=items)))
            if error is not None:
                rec('A4/preview', 'FAIL', err_text(error)[:160])
            else:
                rec('A4/preview', 'PASS' if len(status['items']) == 3 else 'FAIL',
                    ' | '.join('行%s:%s' % (r['row'], r.get('review_state')) for r in status['items']))
                if a.apply:
                    status, error = run(lambda: BatchService().handle(
                        p, 'confirm', batch_id, 'acc-' + uuid.uuid4().hex[:12],
                        expected_scope_hash=status['scope_hash']))
                    if error is not None:
                        rec('A4/confirm', 'FAIL', err_text(error)[:160])
                    else:
                        ok = all((r.get('result') or {}).get('status') == 'pg_saved' for r in status['items'])
                        rec('A4/confirm', 'PASS' if ok else 'FAIL',
                            ' | '.join('行%s:%s' % (r['row'], (r.get('result') or {}).get('status'))
                                       for r in status['items']))
                        nc = q1("SELECT count(*) FROM customers WHERE customer_name=ANY(%s)", ([NAMES['m_customer']],))[0][0]
                        nl = q1("SELECT count(*) FROM leads WHERE company_name=ANY(%s)", ([NAMES['m_lead']],))[0][0]
                        ncc = q1("SELECT count(*) FROM customer_candidates WHERE customer_name=ANY(%s)", ([NAMES['m_candidate']],))[0][0]
                        rec('A4-三表各一', 'PASS' if (nc, nl, ncc) == (1, 1, 1) else 'FAIL',
                            'customers=%s leads=%s candidates=%s' % (nc, nl, ncc))
                        cs = q1("""SELECT c.id,cu.customer_name FROM contacts c
                                   JOIN customers cu ON cu.id=c.customer_id
                                   WHERE cu.customer_name=ANY(%s)""", ([NAMES['m_customer']],))
                        rec('A4-联系人只挂M-Cust', 'PASS' if len(cs) == 1 and cs[0][1] == NAMES['m_customer'] else 'FAIL', str(cs))
                        row = q1("SELECT id FROM customers WHERE customer_name=%s", (NAMES['m_customer'],))
                        ids['M-Cust'] = row[0][0] if row else None

    # ---------- A5a admin 指定负责人 ----------
    if 'A5a' in groups:
        section('A5a 管理员指定负责人（需 admin）')
        if gate('A5a', need_admin=True):
            preview('A5a', {'destination': 'customer', 'owner_salesperson_id': target,
                    'customer': {'customer_name': NAMES['admin_owner']},
                    'contact': {'contact_name': '孙八', 'email': 'sun@granitepeak.com'}})
            confirm('A5a')
            if a.apply:
                row = q1("SELECT id,salesperson_userid,salesperson_name FROM customers WHERE customer_name=%s", (NAMES['admin_owner'],))
                rec('A5a-落表', 'PASS' if row and row[0][1] == target else 'FAIL', str(row))
                ids['Cust2'] = row[0][0] if row else None

    # ---------- A5b 销售指定别人应被拒 ----------
    if 'A5b' in groups:
        section('A5b 普通销售指定他人（需非 admin）')
        if gate('A5b', forbid_admin=True):
            _, error = run(lambda: svc.preview(p, IntakePayload.model_validate(
                {'destination': 'customer', 'owner_salesperson_id': target,
                 'customer': {'customer_name': NAMES['denied']}})))
            expect_error('A5b-销售指定别人', error, 403, ['只有CRM管理员'])

    # ---------- C 单条回归（必须先于改派） ----------
    if 'C' in groups:
        section('C 单条回归（账号 %s）' % a.actor)
        cust, contact_id = ids.get('A3'), ids.get('A3-contact')
        if not a.apply or not cust:
            rec('C组', 'SKIP', '需要 --apply 且 A3 已落表（同一轮 --only 里带 A）')
        else:
            for round_no in (1, 2):
                pv, error = run(lambda: svc.preview(p, IntakePayload.model_validate(
                    {'customer_id': cust, 'opportunity': {'should_create_or_update': True,
                                                          'product_name': 'Cobalt Peptide 1104',
                                                          'stage': '样品测试'}})))
                if error is not None:
                    rec('C1-商机-%d/preview' % round_no, 'FAIL', err_text(error)[:140])
                    break
                obj, error = run(lambda pv=pv: svc.confirm(p, pv['confirmation_token'], 'acc-' + uuid.uuid4().hex[:12]))
                if error is not None:
                    rec('C1-商机-%d/confirm' % round_no, 'FAIL', err_text(error)[:140])
                    break
                opp = (obj.get('objects') or {}).get('opportunity') or {}
                rec('C1-商机-%d' % round_no, 'INFO', 'id=%s created=%s' % (opp.get('id'), opp.get('created')))
                if 'opp' in ids and ids['opp'] != opp.get('id'):
                    rec('C1-商机复用', 'FAIL', '两次 id 不同：%s vs %s' % (ids['opp'], opp.get('id')))
                ids['opp'] = opp.get('id')
            n = q1("""SELECT count(*) FROM opportunities
                      WHERE customer_id=%s AND status='open' AND LOWER(product_name)=LOWER(%s)""",
                   (cust, 'Cobalt Peptide 1104'))[0][0]
            rec('C1-pg-唯一', 'PASS' if n == 1 else 'FAIL', 'open 行数=%d' % n)

            pv, error = run(lambda: svc.preview(p, IntakePayload.model_validate(
                {'customer_id': cust, 'contact': {'contact_name': '李四',
                                                  'email': 'li@cobaltnutrition.com',
                                                  'phone': '+1-555-0199'}})))
            if error is not None:
                rec('C2/preview', 'FAIL', err_text(error)[:140])
            else:
                run(lambda pv=pv: svc.confirm(p, pv['confirmation_token'], 'acc-' + uuid.uuid4().hex[:12]))
                row = q1("SELECT id,email,phone FROM contacts WHERE id=%s", (contact_id,))
                n = q1("SELECT count(*) FROM contacts WHERE email='li@cobaltnutrition.com'")[0][0]
                rec('C2-邮箱保留', 'PASS' if row and row[0][1] == 'li@cobaltnutrition.com' and n == 1 else 'FAIL',
                    '同邮箱行数=%s %s' % (n, row))
                rec('C2-电话更新', 'GAP' if row and row[0][2] == '+1-555-0100' else 'PASS',
                    '当前=%s（期望 +1-555-0199；GAP=contacts 无 UPDATE 分支）' % (row[0][2] if row else None))

            pv, error = run(lambda: svc.preview(p, IntakePayload.model_validate(
                {'customer_id': cust,
                 'contact': {'contact_name': '李四', 'email': 'li@cobaltnutrition.com'},
                 'activity': {'raw_text': '电话沟通，确认样品需求', 'activity_type': '电话'}})))
            if error is not None:
                rec('C3/preview', 'FAIL', err_text(error)[:140])
            else:
                obj, error = run(lambda pv=pv: svc.confirm(p, pv['confirmation_token'], 'acc-' + uuid.uuid4().hex[:12]))
                if error is not None:
                    rec('C3/confirm', 'FAIL', err_text(error)[:140])
                else:
                    row = q1("""SELECT a.id,a.customer_id,a.contact_id,c.customer_id
                                FROM sales_activities a LEFT JOIN contacts c ON c.id=a.contact_id
                                WHERE a.customer_id=%s ORDER BY a.id DESC LIMIT 1""", (cust,))
                    ok = bool(row) and row[0][2] is not None and row[0][3] == row[0][1]
                    rec('C3-活动联系人一致', 'PASS' if ok else 'FAIL', str(row))

    # ---------- B1/B3/B4/B5 改派（需 admin） ----------
    if {'B1', 'B3', 'B4', 'B5'} & groups:
        section('B1/B3/B4/B5 客户改派（需 admin）')
        if gate('B1/B3/B4/B5', need_admin=True):
            cust, m_cust = ids.get('A3'), ids.get('M-Cust')
            if not cust:
                rec('B组', 'SKIP', '缺 A3 客户（同一轮 --only 里带 A）')
            else:
                pv, error = run(lambda: svc.preview(p, IntakePayload.model_validate(
                    {'customer_id': cust, 'owner_salesperson_id': target})))
                if error is not None:
                    rec('B1/preview', 'FAIL', err_text(error)[:140])
                else:
                    rec('B1/preview', 'INFO', brief(pv['preview'],
                                                    ['destination_label', 'previous_owner', 'owner_display_name']))
                    tokens['B1'] = pv['confirmation_token']
                    obj, error = run(lambda: svc.confirm(p, tokens['B1'], 'acc-' + uuid.uuid4().hex[:12]))
                    if error is not None:
                        rec('B1/confirm', 'FAIL', err_text(error)[:140])
                    else:
                        c = (obj.get('objects') or {}).get('customer') or {}
                        rec('B1/confirm', 'PASS' if c.get('owner_salesperson_id') == target else 'FAIL',
                            'previous_owner=%s new=%s' % (c.get('previous_owner'), c.get('owner_salesperson_id')))
                        row = q1("SELECT salesperson_userid,salesperson_name,sync_status FROM customers WHERE id=%s", (cust,))
                        rec('B1-pg', 'PASS' if row and row[0][0] == target and row[0][2] == 'pending' else 'FAIL', str(row))

                    obj2, error = run(lambda: svc.confirm(p, tokens['B1'], 'acc-' + uuid.uuid4().hex[:12]))
                    if error is not None:
                        rec('B4-幂等', 'FAIL', err_text(error)[:140])
                    else:
                        c2 = (obj2.get('objects') or {}).get('customer') or {}
                        rec('B4-幂等', 'PASS' if c2.get('previous_owner') == a.actor else 'FAIL',
                            '第二次 previous_owner=%s（应保持首次的 %s）' % (c2.get('previous_owner'), a.actor))

                _, error = run(lambda: svc.preview(p, IntakePayload.model_validate(
                    {'customer_id': cust, 'owner_salesperson_id': target})))
                expect_error('B5-已归该销售', error, 400, ['无需改派'])

                if not m_cust:
                    rec('B3', 'SKIP', '缺 M-Cust（同一轮 --only 里带 A）')
                else:
                    pv, error = run(lambda: svc.preview(p, IntakePayload.model_validate(
                        {'customer_id': m_cust, 'owner_salesperson_id': target})))
                    if error is not None:
                        rec('B3/preview', 'FAIL', err_text(error)[:140])
                    else:
                        # 偷改必须落到第三个销售，否则"未被覆盖"分不清是快照拦住还是目标本就相同。
                        with get_connection() as conn, conn.cursor() as cur:
                            cur.execute("""UPDATE customers SET salesperson_userid=%s,sync_status='pending',
                                           updated_at=NOW() WHERE id=%s""", ('XuHaoBo', m_cust))
                        _, error = run(lambda pv=pv: svc.confirm(p, pv['confirmation_token'],
                                                                 'acc-' + uuid.uuid4().hex[:12]))
                        expect_error('B3-并发改派', error, 409, ['已变化'])
                        row = q1("SELECT salesperson_userid FROM customers WHERE id=%s", (m_cust,))
                        rec('B3-未被覆盖', 'PASS' if row and row[0][0] == 'XuHaoBo' else 'FAIL',
                            '当前归属=%s（应为偷改的 XuHaoBo，不是改派目标 %s）' % (row[0][0] if row else None, target))

    # ---------- B2 越权（需非 admin） ----------
    if {'B2', 'B2-1', 'B2-2'} & groups:
        section('B2 越权拦截（需非 admin；B2-1 另需 read_all）')
        m_cust, cust2 = ids.get('M-Cust'), ids.get('Cust2')
        if {'B2', 'B2-2'} & groups and gate('B2-2', forbid_admin=True) and m_cust:
            _, error = run(lambda: svc.preview(p, IntakePayload.model_validate(
                {'customer_id': m_cust, 'owner_salesperson_id': target})))
            expect_error('B2-2-销售指定别人', error, 403, ['只有CRM管理员'])
        if {'B2', 'B2-1'} & groups and gate('B2-1', forbid_admin=True, need_read_all=True):
            if not cust2:
                rec('B2-1', 'SKIP', '缺 Cust2（别人的客户）；需先在 admin 档跑 --only A5a')
            else:
                _, error = run(lambda: svc.preview(p, IntakePayload.model_validate(
                    {'customer_id': cust2, 'owner_salesperson_id': a.actor})))
                expect_error('B2-1-越权抢他人客户', error, 403, ['无此资源操作权限'])

    print('\n=== 汇总 ===')
    counts = {}
    for _, verdict, _ in RESULTS:
        counts[verdict] = counts.get(verdict, 0) + 1
    print('  ' + '  '.join('%s=%s' % (k, v) for k, v in sorted(counts.items())))
    bad = [r for r in RESULTS if r[1] == 'FAIL']
    if bad:
        print('  失败项：')
        for case, _, detail in bad:
            print('   - %s：%s' % (case, detail))
    if 'GAP' in counts:
        print('  GAP 不计入通过：C2 电话未更新属已知实现缺口，见文档第 4 节。')
    if not a.apply:
        print('  本次为干跑，未写入。确认无误后加 --apply --yes 重跑。')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
