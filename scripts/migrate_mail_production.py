"""正式库 utide_crm 的显式版本化迁移与副本演练校验。仅由管理员按 docs/mail-production-rollout.md 执行手册运行。

设计约束：
- 目标库名必须由 --database 显式写出：默认要求正好是 utide_crm；加 --rehearsal 时只接受 *_rehearsal / *_copy；
- _test/_dev 数据库一律拒绝，绝不按 DB_NAME 或容器名推断目标；
- 每个版本包在一个事务里，先取 pg_advisory_xact_lock，再执行 SQL 并写入版本与校验值；
- 同名校验值不同即停止，已发布迁移不可修改；
- 已存在同名对象或同名列（异构结构）直接报错，不用 IF NOT EXISTS 掩盖；
- 021（移除全局 Message-ID 唯一约束）必须显式加 --confirm-message-id-drop 才会执行。
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRODUCTION_DATABASE = 'utide_crm'
REHEARSAL_SUFFIXES = ('_rehearsal', '_copy')
FORBIDDEN_SUFFIXES = ('_test', '_dev')
VERSION_TABLE = 'utide_mail_schema_versions'
VERSIONS = (
    dict(version='020_mail_production_upgrade', path='sql/020_mail_production_upgrade.sql', gated=False),
    dict(version='021_message_id_constraint', path='sql/021_message_id_constraint.sql', gated=True),
)
# 正式库当前应已存在
PREEXISTING_REQUIRED = ('agent_users', 'customers', 'contacts', 'customer_candidates',
                        'lead_screening_results', 'customer_email_interactions', 'outreach_email_events')
# 正式库当前应缺失；存在即视为异构对象，须先人工核对
MUST_NOT_EXIST = ('user_resource_permissions', 'access_request_nonces', 'resource_access_audit',
                  'mail_pilot_sync', 'mail_pilot_actions', 'leads', 'lead_contacts', 'lead_conversions',
                  'mail_batches', 'mail_batch_items', 'cei_pilot_uid_key', 'cei_pilot_owner_idx',
                  'cei_pilot_mid_idx', 'cei_business_lead', 'outreach_business_event')
# 本迁移在 customer_email_interactions 上新增的列，任一已存在即须核对
NEW_COLUMNS = ('actor_userid', 'folder', 'uidvalidity', 'uid', 'logical_key', 'refs', 'event_kind',
               'ingest_mode', 'lead_id', 'match_status', 'business_lead_id')
# 020 的 DDL 直接引用的既有列：缺失则建视图/索引必然失败，预检必须拦住
MIGRATION_REQUIRED_COLUMNS = {
    'customer_email_interactions': ('id', 'mailbox', 'direction', 'sender_email', 'recipient_emails', 'subject',
                                    'body_text', 'received_at', 'sent_at', 'message_id', 'customer_id', 'created_at'),
    'outreach_email_events': ('lead_id', 'mailbox', 'message_id'),
}
# 应用写入路径依赖的既有列（口径见 app/api.py、app/leads/store.py、dev/customer_email_interactions.sql）
# 只作为提示列入报告，不阻塞迁移：这些列属现有 CRM 结构，是否已在正式库需独立核对
APP_WRITE_COLUMNS = {
    'customers': ('customer_name', 'source', 'salesperson_userid', 'salesperson_name', 'sync_status', 'db_customer_code'),
    'contacts': ('customer_id', 'contact_name', 'email', 'salesperson_userid', 'salesperson_name', 'sync_status',
                 'db_contact_code'),
    'customer_email_interactions': ('response_status',),
}
PRESERVED_TABLES = ('agent_users', 'customers', 'contacts', 'customer_candidates',
                    'lead_screening_results', 'customer_email_interactions', 'outreach_email_events')
VIEW_COLUMNS = ('id', 'actor_userid', 'mailbox', 'folder', 'uidvalidity', 'uid', 'message_id', 'logical_key',
                'direction', 'sender', 'recipients', 'subject', 'body', 'refs', 'occurred_at', 'event_kind',
                'ingest_mode', 'lead_id', 'customer_id', 'match_status', 'created_at', 'business_lead_id')


def connect(database):
    # 延迟导入：本模块的守卫逻辑不依赖数据库驱动，可在未装 psycopg 的环境做静态校验
    try:
        import psycopg

        from app.db import DB_CONFIG
    except ImportError as error:
        raise RuntimeError('缺少 psycopg/python-dotenv，请在装好 requirements 的环境运行（见执行手册第 3 节）') from error
    config = dict(DB_CONFIG)
    config['dbname'] = database
    return psycopg.connect(**config)


def check_target(actual, requested, rehearsal):
    if not requested or actual != requested:
        raise ValueError(f'目标库不匹配：请求 {requested}，实际 {actual}')
    if actual.endswith(FORBIDDEN_SUFFIXES):
        raise ValueError(f'{actual} 是 _test/_dev 库，本脚本拒绝执行')
    if rehearsal:
        if not actual.endswith(REHEARSAL_SUFFIXES):
            raise ValueError(f'演练模式只接受 *_rehearsal / *_copy，收到 {actual}')
    elif actual != PRODUCTION_DATABASE:
        raise ValueError(f'非演练模式只接受 {PRODUCTION_DATABASE}，收到 {actual}；演练请加 --rehearsal')


def relation_kind(conn, name):
    row = conn.execute('SELECT relkind FROM pg_class WHERE oid = to_regclass(%s)', (name,)).fetchone()
    return row[0] if row else None


def table_columns(conn, name):
    rows = conn.execute('''SELECT column_name FROM information_schema.columns
                           WHERE table_schema = current_schema() AND table_name = %s''', (name,)).fetchall()
    return {r[0] for r in rows}


def version_rows(conn):
    if not relation_kind(conn, VERSION_TABLE):
        return {}
    return {r[0]: r[1] for r in conn.execute(f'SELECT version, checksum FROM {VERSION_TABLE}').fetchall()}


def digests():
    return {item['version']: hashlib.sha256((ROOT / item['path']).read_text(encoding='utf-8').encode()).hexdigest()
            for item in VERSIONS}


def preflight(conn, database, rehearsal):
    applied = version_rows(conn)
    checksums = digests()
    pending = [item['version'] for item in VERSIONS if item['version'] not in applied]
    report = dict(
        database=database, mode='rehearsal' if rehearsal else 'production',
        existing_required=sorted(n for n in PREEXISTING_REQUIRED if relation_kind(conn, n)),
        conflicting=sorted(n for n in MUST_NOT_EXIST if relation_kind(conn, n)),
        applied_versions=sorted(applied), pending=pending,
    )
    missing_required = [n for n in PREEXISTING_REQUIRED if not relation_kind(conn, n)]
    if missing_required:
        raise ValueError('正式库缺少发布前置对象：' + ', '.join(missing_required))
    # 020 未应用时才要求目标对象缺失；020 已应用后再核对“必须缺失”会把已建对象误报为冲突
    if '020_mail_production_upgrade' in pending and report['conflicting']:
        raise ValueError('已存在同名对象，须先人工核对结构（不能用 IF NOT EXISTS 掩盖）：' + ', '.join(report['conflicting']))

    if not relation_kind(conn, 'agent_users'):
        raise ValueError('缺少 agent_users')
    unique_owner = conn.execute('''SELECT 1 FROM pg_index i JOIN pg_attribute a
                                    ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
                                   WHERE i.indrelid = 'agent_users'::regclass AND i.indisunique
                                     AND a.attname = 'wecom_userid' LIMIT 1''').fetchone()
    if not unique_owner:
        raise ValueError('agent_users.wecom_userid 缺少唯一约束，无法建立外键；先核对人数与重复值再单独处理')

    missing_required_columns, missing_app_columns = {}, {}
    for collection, target in ((MIGRATION_REQUIRED_COLUMNS, missing_required_columns),
                               (APP_WRITE_COLUMNS, missing_app_columns)):
        for table, columns in collection.items():
            present = table_columns(conn, table)
            absent = [c for c in columns if c not in present]
            if absent:
                target[table] = absent
    report['app_write_columns_missing'] = missing_app_columns
    if missing_required_columns:
        raise ValueError('缺少 020 引用的既有列，先补结构再迁移：'
                         + json.dumps(missing_required_columns, ensure_ascii=False))

    existing_new = sorted(c for c in NEW_COLUMNS if c in table_columns(conn, 'customer_email_interactions'))
    if '020_mail_production_upgrade' in pending and existing_new:
        raise ValueError('customer_email_interactions 已存在本迁移要新增的列，须先核对：' + ', '.join(existing_new))
    report['existing_new_columns'] = existing_new

    for item in VERSIONS:
        if item['version'] in applied:
            if applied[item['version']] != checksums[item['version']]:
                raise ValueError(f"{item['version']} 已应用但校验值不同，已停止；不能修改已发布迁移")
            report.setdefault('already_applied', []).append(item['version'])
    return report


def apply_versions(conn, database, rehearsal, confirm_message_id_drop):
    check_target(conn.execute('SELECT current_database()').fetchone()[0], database, rehearsal)
    report = preflight(conn, database, rehearsal)
    checksums = digests()
    applied = []
    for item in VERSIONS:
        if item['version'] in report.get('already_applied', []):
            continue
        if item['gated'] and not confirm_message_id_drop:
            report.setdefault('skipped_gated', []).append(item['version'])
            continue
        text = (ROOT / item['path']).read_text(encoding='utf-8')
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('utide:mail-schema'))")
            if rehearsal:
                conn.execute("SELECT set_config('utide.mail_rehearsal', 'on', true)")
            conn.execute(f'''CREATE TABLE IF NOT EXISTS {VERSION_TABLE}(
                version TEXT PRIMARY KEY, checksum TEXT NOT NULL, applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW())''')
            conn.execute(text)
            conn.execute(f'INSERT INTO {VERSION_TABLE}(version, checksum) VALUES (%s, %s)',
                         (item['version'], checksums[item['version']]))
        applied.append(item['version'])
    report['applied'] = applied
    return report


def snapshot(conn):
    data = {}
    for table in PRESERVED_TABLES:
        columns = table_columns(conn, table)
        if 'id' in columns:
            count, max_id = conn.execute(f'SELECT count(*), max(id) FROM {table}').fetchone()
        else:
            count, max_id = conn.execute(f'SELECT count(*), NULL FROM {table}').fetchone()
        data[table] = dict(count=count, max_id=max_id)
    return data


def verify(conn, baseline):
    result = dict(database=conn.execute('SELECT current_database()').fetchone()[0], preserved={}, problems=[])
    current = snapshot(conn)
    for table, before in (baseline or {}).items():
        now = current.get(table)
        if now != before:
            result['problems'].append(f'{table} 行数或最大ID变化：{before} -> {now}')
        result['preserved'][table] = dict(before=before, after=now)

    for name in ('user_resource_permissions', 'access_request_nonces', 'resource_access_audit',
                 'mail_pilot_sync', 'mail_pilot_actions', 'leads', 'lead_contacts', 'lead_conversions',
                 'mail_batches', 'mail_batch_items'):
        if relation_kind(conn, name) is None:
            result['problems'].append(f'缺少迁移后应有的对象：{name}')
    if relation_kind(conn, 'mail_pilot_messages') != 'v':
        result['problems'].append('mail_pilot_messages 不是视图')
    else:
        columns = conn.execute('''SELECT column_name FROM information_schema.columns
                                  WHERE table_schema = current_schema() AND table_name = 'mail_pilot_messages'
                                  ORDER BY ordinal_position''').fetchall()
        actual = tuple(r[0] for r in columns)
        if actual != VIEW_COLUMNS:
            result['problems'].append(f'mail_pilot_messages 列顺序与预期不符：{actual}')

    orphans = conn.execute('''SELECT count(*) FROM customer_email_interactions c
                               WHERE c.business_lead_id IS NOT NULL
                                 AND NOT EXISTS (SELECT 1 FROM leads l WHERE l.id = c.business_lead_id)''').fetchone()[0]
    if orphans:
        result['problems'].append(f'business_lead_id 存在 {orphans} 行孤儿引用')
    unlinked = conn.execute('''SELECT count(*) FROM outreach_email_events
                                WHERE num_nonnulls(lead_id, business_lead_id) <> 1''').fetchone()[0]
    if unlinked:
        result['problems'].append(f'outreach_email_events 有 {unlinked} 行线索关联数不等于 1')
    result['state'] = 'ok' if not result['problems'] else 'failed'
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--database', required=True, help='显式写出目标库：正式为 utide_crm，演练为 *_rehearsal / *_copy')
    parser.add_argument('--mode', choices=('preflight', 'apply', 'snapshot', 'verify'), default='preflight')
    parser.add_argument('--rehearsal', action='store_true', help='演练模式：只接受 *_rehearsal / *_copy')
    parser.add_argument('--confirm-message-id-drop', action='store_true',
                        help='确认无外部依赖后，才允许应用 021 移除全局 Message-ID 唯一约束')
    parser.add_argument('--snapshot', default='mail-production-baseline.json',
                        help='snapshot 模式写出基线；verify 模式读取该基线')
    args = parser.parse_args(argv)
    path = Path(args.snapshot)
    try:
        with connect(args.database) as conn:
            actual = conn.execute('SELECT current_database()').fetchone()[0]
            check_target(actual, args.database, args.rehearsal)
            if args.mode == 'preflight':
                result = preflight(conn, actual, args.rehearsal)
            elif args.mode == 'snapshot':
                result = dict(database=actual, snapshot=snapshot(conn))
                path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
                result = dict(database=actual, snapshot_path=str(path), tables=len(result['snapshot']))
            elif args.mode == 'apply':
                result = apply_versions(conn, actual, args.rehearsal, args.confirm_message_id_drop)
            else:
                baseline = json.loads(path.read_text(encoding='utf-8'))['snapshot'] if path.exists() else None
                if baseline is None:
                    raise ValueError(f'缺少基线文件 {path}，先运行 --mode snapshot')
                result = verify(conn, baseline)
    except Exception as error:
        print(json.dumps(dict(database=args.database, state='stopped', error_type=type(error).__name__,
                              error=str(error).strip()), ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get('state', 'ok') == 'ok' else 2


if __name__ == '__main__':
    sys.exit(main())
