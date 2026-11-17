"""候选代码契约检查：函数签名 + 只读 SQL 结构。

在候选镜像内运行：
    python check_candidate_contracts.py --signatures-only
    CANDIDATE_PG_DSN=... python check_candidate_contracts.py --expect-database utide_candidate_verify

SQL 部分只执行 SELECT / information_schema 查询，不写库。数据库名不符合 --expect-database 时直接退出。
"""
import argparse
import inspect
import os
import sys

SIGNATURES = [
    ('app.mail.pilot', 'PilotService', 'handle', ['p', 'request', 'grant']),
    ('app.mail.pilot', 'PilotService', 'save_reviewed', ['p', 'data', 'grant']),
    ('app.mail.pilot', 'PilotService', 'confirm', ['p', 'token']),
    ('app.mail.pilot', 'PilotService', 'execute_reviewed_action', ['p', 'address', 'row', 'guard']),
    ('app.mail.pilot', 'PilotService', '_execute_reviewed_action', ['p', 'address', 'row', 'guard']),
    ('app.mail.store', 'MailStore', 'execution_lock', ['p', 'mailbox', 'action_id']),
    ('app.mail.store', 'MailStore', 'reconcile_receipt', ['p', 'mailbox', 'action_id', 'receipt']),
    ('app.mail.store', 'MailStore', 'claim', ['p', 'mailbox', 'digest']),
    ('app.mail.store', 'MailStore', 'finish', ['p', 'mailbox', 'digest', 'state', 'result']),
    ('app.mail.batch', 'BatchService', 'handle', ['p', 'request', 'grant']),
    ('app.mail.batch', 'BatchService', 'dispatch', ['worker', 'actor', 'address', 'bid', 'args']),
    ('app.mail.batch', 'BatchService', 'confirm', ['p', 'token']),
    ('app.mail.batch', 'BatchService', 'save', ['actor', 'address', 'bid']),
    ('app.document_files', 'FileService', 'parse', ['actor', 'file_id', 'mode']),
]

# 由 guard after 的 INSERT/UPDATE/SELECT 推导出的最小结构要求（迁移 020 定义）。
COLUMNS = {
    'mail_pilot_actions': {
        'id': 'uuid', 'actor_userid': 'text', 'mailbox': 'text', 'token_hash': 'text',
        'dedupe_hash': 'text', 'payload': 'jsonb', 'target_hash': 'text',
        'expires_at': 'timestamp with time zone', 'state': 'text', 'result': 'text',
        'updated_at': 'timestamp with time zone',
    },
    'mail_batches': {
        'id': 'uuid', 'actor_userid': 'text', 'mailbox': 'text', 'filename': 'text',
        'state': 'text', 'confirmation': 'text',
        'expires_at': 'timestamp with time zone', 'snapshot': 'jsonb',
        'binding_hash': 'text', 'created_at': 'timestamp with time zone',
        'updated_at': 'timestamp with time zone',
    },
    'mail_batch_items': {
        'id': 'bigint', 'batch_id': 'uuid', 'row_number': 'integer', 'input': 'jsonb',
        'state': 'text', 'error': 'text', 'target_id': 'bigint', 'subject': 'text',
        'body': 'text', 'facts_version': 'text', 'version': 'integer', 'action_id': 'uuid',
        'updated_at': 'timestamp with time zone',
    },
}
NOT_NULL = {
    'mail_pilot_actions': ('id', 'actor_userid', 'mailbox', 'token_hash', 'dedupe_hash',
                           'payload', 'target_hash', 'expires_at', 'state', 'updated_at'),
    'mail_batches': ('id', 'actor_userid', 'mailbox', 'filename', 'state', 'created_at', 'updated_at'),
    'mail_batch_items': ('id', 'batch_id', 'row_number', 'input', 'state', 'error', 'subject',
                         'body', 'facts_version', 'version', 'updated_at'),
}
DEFAULTS = {
    'mail_pilot_actions': {'state': 'pending', 'updated_at': None},
    'mail_batches': {'state': None, 'updated_at': None},
    'mail_batch_items': {'version': None, 'updated_at': None},
}
REQUIRED_CONSTRAINTS = {
    'mail_pilot_actions': ('PRIMARYKEY', 'UNIQUE(TOKEN_HASH)',
                           'UNIQUE(ACTOR_USERID,MAILBOX,DEDUPE_HASH)'),
    'mail_batches': ('PRIMARYKEY', 'UNIQUE(CONFIRMATION)'),
    'mail_batch_items': ('PRIMARYKEY', 'FOREIGNKEY(BATCH_ID)REFERENCESMAIL_BATCHES(ID)',
                         'UNIQUE(BATCH_ID,ROW_NUMBER)',
                         'FOREIGNKEY(ACTION_ID)REFERENCESMAIL_PILOT_ACTIONS(ID)'),
}
REQUIRED_STATES = {
    'mail_pilot_actions': ('PENDING', 'CREATING', 'DRAFT_CREATED', 'OUTCOME_UNKNOWN'),
    'mail_batches': ('PREVIEW', 'READY', 'REVIEW', 'SAVING', 'DONE'),
    'mail_batch_items': ('DRAFT_CREATED', 'OUTCOME_UNKNOWN', 'SKIPPED', 'FAILED'),
}


def table_columns(cur, table):
    cur.execute('''SELECT column_name,data_type,is_nullable,column_default
                   FROM information_schema.columns
                   WHERE table_schema='public' AND table_name=%s''', (table,))
    return {row[0]: {'type': row[1], 'nullable': row[2] == 'YES', 'default': row[3]}
            for row in cur.fetchall()}


def table_constraints(cur, table):
    cur.execute('''SELECT contype,pg_get_constraintdef(oid) FROM pg_constraint
                   WHERE conrelid=%s::regclass''', ('public.' + table,))
    return [(kind, ''.join(definition.split()).upper()) for kind, definition in cur.fetchall()]


def check_sql(expect_database):
    import psycopg
    dsn = os.getenv('CANDIDATE_PG_DSN', '')
    if not dsn and not os.getenv('PGDATABASE'):
        print('SKIP sql: 未设置 CANDIDATE_PG_DSN 或 PG* 环境变量')
        return 0
    failures = []
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute('SELECT current_user,current_database()')
        user, database = cur.fetchone()
        print('target database:', database, 'user:', user)
        if expect_database and database != expect_database:
            print('FAIL database mismatch: expected %s' % expect_database)
            return 1
        cur.execute("SELECT has_schema_privilege(current_user,'public','USAGE')")
        if not cur.fetchone()[0]:
            failures.append('FAIL access: %s 缺少 schema public USAGE' % user)
        for table, expected in COLUMNS.items():
            columns = table_columns(cur, table)
            for name, expected_type in expected.items():
                info = columns.get(name)
                if not info:
                    failures.append('%s 缺少列 %s' % (table, name))
                    continue
                if info['type'] != expected_type:
                    failures.append('%s.%s 类型 %s，期望 %s' % (table, name, info['type'], expected_type))
            for name in NOT_NULL.get(table, ()):
                if name in columns and columns[name]['nullable']:
                    failures.append('%s.%s 允许 NULL，与候选写入语义不符' % (table, name))
            for name, expected_default in DEFAULTS.get(table, {}).items():
                actual = (columns.get(name) or {}).get('default') or ''
                if expected_default is None:
                    if not actual:
                        failures.append('%s.%s 缺少默认值（INSERT 未显式写入）' % (table, name))
                elif expected_default not in actual:
                    failures.append('%s.%s 默认值缺少 %s' % (table, name, expected_default))
            constraints = table_constraints(cur, table)
            definitions = [definition for _, definition in constraints]
            for required in REQUIRED_CONSTRAINTS.get(table, ()):
                if not any(required in definition for definition in definitions):
                    failures.append('%s 缺少约束 %s' % (table, required))
            state_check = ' '.join(d for k, d in constraints if k == 'c')
            for state in REQUIRED_STATES.get(table, ()):
                if state not in state_check:
                    failures.append('%s 的 state CHECK 缺少 %s' % (table, state))
            cur.execute("SELECT has_table_privilege(current_user,%s,'SELECT,INSERT,UPDATE,DELETE')",
                        ('public.' + table,))
            if not cur.fetchone()[0]:
                failures.append('FAIL access: %s 对 %s 缺少 SELECT/INSERT/UPDATE/DELETE' % (user, table))
            print(' ', table, 'columns', len(columns), 'constraints', len(constraints))
        cur.execute("SELECT pg_get_serial_sequence('public.mail_batch_items','id')")
        sequence = cur.fetchone()[0]
        if sequence:
            cur.execute('SELECT has_sequence_privilege(current_user,%s,%s)',
                        (sequence, 'USAGE,SELECT'))
            if not cur.fetchone()[0]:
                failures.append('FAIL access: %s 对序列 %s 缺少 USAGE/SELECT' % (user, sequence))
        cur.execute("SELECT hashtextextended('verify',0)")
        cur.fetchone()
    if failures:
        for item in failures:
            print('FAIL', item)
        return 1
    print('OK sql: 3 张表结构与权限符合候选读写')
    return 0


def check_signatures():
    failures = []
    for module_name, class_name, method, expected in SIGNATURES:
        try:
            module = __import__(module_name, fromlist=[class_name])
            target = getattr(getattr(module, class_name), method)
            params = [name for name in inspect.signature(target).parameters if name != 'self']
        except Exception as error:  # noqa: BLE001 - 汇总为契约失败
            failures.append('%s.%s.%s 导入失败: %s' % (module_name, class_name, method, error))
            continue
        if params != expected:
            failures.append('%s.%s.%s 参数为 %s，期望 %s' % (module_name, class_name, method, params, expected))
    from app.document_files import processing_lock
    if not inspect.signature(processing_lock).parameters:
        failures.append('processing_lock 缺少 path 参数')
    if failures:
        for item in failures:
            print('FAIL', item)
        return 1
    print('OK signatures: %d 项' % (len(SIGNATURES) + 1))
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--signatures-only', action='store_true')
    parser.add_argument('--expect-database', default=None)
    args = parser.parse_args()
    status = check_signatures()
    if status == 0 and not args.signatures_only:
        status = check_sql(args.expect_database)
    return status


if __name__ == '__main__':
    sys.exit(main())
