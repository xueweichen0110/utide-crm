"""Explicit migration for durable batch research in utide_dev, utide_test or utide_crm."""
import argparse
import hashlib
import json
from pathlib import Path

from app.db import get_connection

ROOT=Path(__file__).resolve().parents[1]
VERSION='023_mail_research_jobs'
ALLOWED={'utide_dev','utide_test','utide_crm'}


def migrate(conn,expected,apply=False):
    actual=conn.execute('SELECT current_database()').fetchone()[0]
    if actual!=expected or actual not in ALLOWED:
        raise ValueError('数据库名与显式目标不匹配；仅允许 utide_dev、utide_test 或 utide_crm。')
    text=(ROOT/'sql/023_mail_research_jobs.sql').read_text(encoding='utf-8')
    digest=hashlib.sha256(text.encode()).hexdigest()
    if apply:conn.execute("SELECT pg_advisory_xact_lock(hashtext('utide:mail-schema'))")
    if not conn.execute("SELECT to_regclass('utide_mail_schema_versions') IS NOT NULL").fetchone()[0]:
        raise ValueError('缺少邮箱 schema 版本表，请先执行既有邮箱迁移。')
    for name in ('mail_batches','mail_batch_items','agent_users'):
        if not conn.execute('SELECT to_regclass(%s)',(name,)).fetchone()[0]:raise ValueError('缺少前置对象：'+name)
    row=conn.execute('SELECT checksum FROM utide_mail_schema_versions WHERE version=%s',(VERSION,)).fetchone()
    if row:
        if row[0]!=digest:raise ValueError('迁移校验值不同，已停止。')
        return dict(database=actual,state='already_applied',version=VERSION)
    for name in ('mail_research_jobs','mail_research_job_items'):
        if conn.execute('SELECT to_regclass(%s)',(name,)).fetchone()[0]:raise ValueError('发现未登记的同名对象，已停止。')
    if not apply:return dict(database=actual,state='preview',version=VERSION)
    conn.execute(text)
    conn.execute('INSERT INTO utide_mail_schema_versions(version,checksum) VALUES(%s,%s)',(VERSION,digest))
    return dict(database=actual,state='applied',version=VERSION)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args(argv)
    with get_connection() as conn:
        result=migrate(conn,args.database,args.apply)
        if not args.apply:conn.rollback()
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
