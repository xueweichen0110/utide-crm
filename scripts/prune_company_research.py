"""Preview/apply pruning of terminal public research and caches older than 60 days."""
import argparse
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
from psycopg.rows import dict_row
from app.db import get_connection
from app.research_runner import ROOT,cache_paths

def prune(conn,database,private_root,apply=False):
    actual=conn.execute('SELECT current_database()').fetchone()[0]
    if actual!=database or actual not in {'utide_dev','utide_test','utide_crm'}:raise ValueError('数据库与显式目标不匹配')
    cutoff=datetime.now(timezone.utc)-timedelta(days=60)
    with conn.cursor(row_factory=dict_row) as cur:
        jobs=cur.execute("SELECT id,actor_userid,items FROM company_research_jobs WHERE state IN ('completed','partial','failed') AND completed_at<%s",(cutoff,)).fetchall()
    report={'database':actual,'mode':'apply' if apply else 'preview','eligible_jobs':len(jobs),'jobs_pruned':0,'cache_files_pruned':0,'skipped':0}
    for job in jobs:
        files={file for item in job['items'] for file in cache_paths(private_root,job['actor_userid'],job['id'],item['id'],item['company_name'])}
        if not apply:continue
        key=f'utide:company-research:{job["actor_userid"]}:{job["id"]}'
        if not conn.execute('SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0))',(key,)).fetchone()[0]:
            conn.rollback();report['skipped']+=1;continue
        locks=[]
        try:
            for file in sorted(files,key=str):
                lock=Path(str(file)+'.lock');lock.parent.mkdir(parents=True,exist_ok=True)
                fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd);locks.append(lock)
            deleted=conn.execute("DELETE FROM company_research_jobs WHERE id=%s AND actor_userid=%s AND state IN ('completed','partial','failed') AND completed_at<%s",
                (job['id'],job['actor_userid'],cutoff))
            if deleted.rowcount:
                for file in files:
                    if file.exists():file.unlink();report['cache_files_pruned']+=1
                report['jobs_pruned']+=1
            conn.commit()
        except FileExistsError:
            conn.rollback();report['skipped']+=1
        finally:
            for lock in locks:lock.unlink(missing_ok=True)
    if not apply:conn.rollback()
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--database',required=True);parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    with get_connection() as conn:report=prune(conn,args.database,ROOT/'.private',args.apply)
    print(json.dumps(report,ensure_ascii=False))
