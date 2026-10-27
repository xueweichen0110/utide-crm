"""Explicit, versioned test-only mail-batch migration. No production support."""
import argparse
import hashlib
import json
from pathlib import Path
from app.db import get_connection
from scripts.migrate_sales_leads import check_target

ROOT=Path(__file__).resolve().parents[1]
VERSION='019_mail_batches'


def migrate(conn,expected,apply=False):
    actual=conn.execute('SELECT current_database()').fetchone()[0]
    check_target(actual,expected)
    text=(ROOT/'sql/019_mail_batches.sql').read_text(encoding='utf-8')
    digest=hashlib.sha256(text.encode()).hexdigest()
    if apply: conn.execute("SELECT pg_advisory_xact_lock(hashtext('utide:mail-schema'))")
    for name in ('utide_mail_schema_versions','leads','lead_contacts','mail_pilot_actions'):
        if not conn.execute('SELECT to_regclass(%s)',(name,)).fetchone()[0]:
            raise ValueError('缺少前置对象：'+name)
    row=conn.execute('SELECT checksum FROM utide_mail_schema_versions WHERE version=%s',(VERSION,)).fetchone()
    if row:
        if row[0]!=digest: raise ValueError('迁移校验值不同，已停止。')
        return dict(database=actual,state='already_applied',version=VERSION)
    for name in ('mail_batches','mail_batch_items'):
        if conn.execute('SELECT to_regclass(%s)',(name,)).fetchone()[0]:
            raise ValueError('存在未登记的同名批次对象，已停止。')
    if not apply: return dict(database=actual,state='preview',version=VERSION)
    conn.execute(text)
    conn.execute('INSERT INTO utide_mail_schema_versions(version,checksum) VALUES(%s,%s)',(VERSION,digest))
    return dict(database=actual,state='applied',version=VERSION)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    with get_connection() as conn:
        result=migrate(conn,args.database,args.apply)
        if not args.apply: conn.rollback()
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__': main()
