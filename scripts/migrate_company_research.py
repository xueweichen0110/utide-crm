"""Explicit owner-scoped public research migration, independent of email schema."""
import argparse
import hashlib
import json
from pathlib import Path
from app.db import get_connection

ROOT=Path(__file__).resolve().parents[1]
VERSION='024_company_research_jobs'

def migrate(conn,database,apply=False):
    actual=conn.execute('SELECT current_database()').fetchone()[0]
    if actual!=database or actual not in {'utide_dev','utide_test','utide_crm'}:raise ValueError('数据库与显式目标不匹配')
    text=(ROOT/'sql/024_company_research_jobs.sql').read_text(encoding='utf-8')
    digest=hashlib.sha256(text.encode()).hexdigest()
    if apply:conn.execute("SELECT pg_advisory_xact_lock(hashtext('utide:company-research-schema'))")
    if not conn.execute("SELECT to_regclass('agent_users')").fetchone()[0]:raise ValueError('缺少身份表')
    registry=bool(conn.execute("SELECT to_regclass('utide_research_schema_versions')").fetchone()[0])
    row=conn.execute('SELECT checksum FROM utide_research_schema_versions WHERE version=%s',(VERSION,)).fetchone() if registry else None
    if row:
        if row[0]!=digest:raise ValueError('迁移校验值不同，停止')
        return {'database':actual,'state':'already_applied','version':VERSION}
    if conn.execute("SELECT to_regclass('company_research_jobs')").fetchone()[0]:raise ValueError('发现未登记的同名表，停止')
    if not apply:return {'database':actual,'state':'preview','version':VERSION}
    if not registry:conn.execute('CREATE TABLE utide_research_schema_versions(version TEXT PRIMARY KEY,checksum TEXT NOT NULL,applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW())')
    conn.execute(text)
    conn.execute('INSERT INTO utide_research_schema_versions(version,checksum) VALUES(%s,%s)',(VERSION,digest))
    return {'database':actual,'state':'applied','version':VERSION}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--database',required=True);parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    with get_connection() as conn:
        result=migrate(conn,args.database,args.apply)
        if not args.apply:conn.rollback()
    print(json.dumps(result,ensure_ascii=False))
