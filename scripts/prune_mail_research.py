"""Prune terminal company-research results older than 60 days; preview unless --apply."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path

from app.db import get_connection
from psycopg.rows import dict_row

ROOT=Path(__file__).resolve().parents[1]
ALLOWED={'utide_dev','utide_test','utide_crm'}
RETENTION_DAYS=60


def cache_paths(private_root,actor,batch_id,item_id,company):
    actor_dir=hashlib.sha256(actor.encode()).hexdigest()[:32]
    scope=json.dumps([actor,f'batch:{batch_id}',f'{item_id}:{company}'],ensure_ascii=False,separators=(',',':'))
    base=Path(private_root)/'mail_research'/actor_dir
    return [base/(hashlib.sha256((kind+'\n'+scope).encode()).hexdigest()+'.json') for kind in ('search','fetch','render','quality')]


def prune(conn,database,private_root,apply=False,now=None):
    actual=conn.execute('SELECT current_database()').fetchone()[0]
    if actual!=database or actual not in ALLOWED:
        raise ValueError('数据库名与显式目标不匹配；仅允许 utide_dev、utide_test 或 utide_crm。')
    for name in ('mail_research_jobs','mail_research_job_items','mail_batch_items'):
        if not conn.execute('SELECT to_regclass(%s)',(name,)).fetchone()[0]:
            raise ValueError('缺少调查表：'+name)
    cutoff=(now or datetime.now(timezone.utc))-timedelta(days=RETENTION_DAYS)
    with conn.cursor(row_factory=dict_row) as cur:
        rows=cur.execute('''SELECT j.id,j.batch_id,j.actor_userid,i.id AS item_id,
            i.input->>'company_name' AS company_name
            FROM mail_research_jobs j
            JOIN mail_research_job_items ji ON ji.job_id=j.id
            JOIN mail_batch_items i ON i.id=ji.batch_item_id
            WHERE j.state IN ('completed','failed') AND j.completed_at < %s
            ORDER BY j.id,i.id''',(cutoff,)).fetchall()
    jobs={}
    for row in rows:
        job_id=str(row['id'])
        jobs.setdefault(job_id,{'batch_id':str(row['batch_id']),'actor':row['actor_userid'],'scopes':set()})
        if row['company_name']:
            jobs[job_id]['scopes'].add((row['item_id'],row['company_name']))
    report={'database':actual,'retention_days':RETENTION_DAYS,'mode':'apply' if apply else 'preview',
        'eligible_jobs':len(jobs),'jobs_pruned':0,'cache_files_pruned':0,'jobs_skipped_locked':0,'jobs_failed':0}
    for job_id,job in jobs.items():
        files={p for item_id,company in job['scopes'] for p in cache_paths(private_root,job['actor'],job['batch_id'],item_id,company)}
        locks=[Path(str(p)+'.lock') for p in files]
        existing=[p for p in files if p.is_file()]
        active=any(p.exists() for p in locks)
        if not apply:
            if active:report['jobs_skipped_locked']+=1
            else:report['cache_files_pruned']+=len(existing)
            continue
        if active:
            report['jobs_skipped_locked']+=1
            continue
        acquired=[]
        try:
            for lock in sorted(locks,key=str):
                lock.parent.mkdir(parents=True,exist_ok=True)
                fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
                os.close(fd);acquired.append(lock)
            for file in existing:
                try:file.unlink()
                except FileNotFoundError:pass
            deleted=conn.execute("DELETE FROM mail_research_jobs WHERE id=%s AND state IN ('completed','failed') AND completed_at < %s",
                (job_id,cutoff))
            conn.commit()
            if deleted.rowcount:
                report['jobs_pruned']+=1
                report['cache_files_pruned']+=len(existing)
        except FileExistsError:
            report['jobs_skipped_locked']+=1
        except Exception:
            conn.rollback();report['jobs_failed']+=1
        finally:
            for lock in acquired:
                try:lock.unlink()
                except FileNotFoundError:pass
    if not apply:conn.rollback()
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',required=True)
    parser.add_argument('--apply',action='store_true',help='Actually delete eligible research rows and caches')
    args=parser.parse_args(argv)
    with get_connection() as conn:
        result=prune(conn,args.database,ROOT/'.private',args.apply)
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
