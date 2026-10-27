"""Explicit test-only upgrade. Never executed by an API connection."""
import argparse
import hashlib
import json
from pathlib import Path
from app.db import get_connection

ROOT=Path(__file__).resolve().parents[1]
VERSION='018_sales_leads'


def check_target(actual,expected):
    if not expected or actual!=expected or not actual.endswith(('_test','_dev')):
        raise ValueError('仅允许明确指定并匹配的_test/_dev数据库；不支持正式库。')


def migrate(conn,expected,apply=False):
    actual=conn.execute('SELECT current_database()').fetchone()[0]
    check_target(actual,expected)
    text=(ROOT/'sql/018_sales_leads.sql').read_text(encoding='utf-8')
    digest=hashlib.sha256(text.encode()).hexdigest()
    if apply: conn.execute("SELECT pg_advisory_xact_lock(hashtext('utide:mail-schema'))")
    has_versions=conn.execute("SELECT to_regclass('utide_mail_schema_versions') IS NOT NULL").fetchone()[0]
    if has_versions:
        row=conn.execute('SELECT checksum FROM utide_mail_schema_versions WHERE version=%s',(VERSION,)).fetchone()
        if row:
            if row[0]!=digest: raise ValueError('已应用迁移校验值不同，已停止；不能修改已发布迁移。')
            return dict(database=actual,state='already_applied',version=VERSION)
    for name in ('leads','lead_contacts','lead_conversions'):
        if conn.execute('SELECT to_regclass(%s)',(name,)).fetchone()[0]:
            raise ValueError('存在未登记的同名线索对象，需核对结构，已停止。')
    for name in ('agent_users','customer_candidates','lead_screening_results','customers','contacts',
                 'customer_email_interactions','outreach_email_events','mail_pilot_sync','mail_pilot_actions',
                 'mail_pilot_messages','resource_access_audit'):
        if not conn.execute('SELECT to_regclass(%s)',(name,)).fetchone()[0]:
            raise ValueError('缺少前置对象：'+name)
    if not apply: return dict(database=actual,state='preview',version=VERSION)
    conn.execute('''CREATE TABLE IF NOT EXISTS utide_mail_schema_versions(
        version TEXT PRIMARY KEY,checksum TEXT NOT NULL,applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW())''')
    conn.execute(text)
    conn.execute('INSERT INTO utide_mail_schema_versions(version,checksum) VALUES(%s,%s)',(VERSION,digest))
    return dict(database=actual,state='applied',version=VERSION)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',required=True,help='明确写出目标_test/_dev数据库')
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args(argv)
    with get_connection() as conn:
        result=migrate(conn,args.database,args.apply)
        if not args.apply: conn.rollback()
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
