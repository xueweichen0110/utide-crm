"""Durable, owner-scoped state for background company research."""
from contextlib import contextmanager
import uuid

from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.db import get_connection


class ResearchStore:
    @contextmanager
    def lock(self, actor, mailbox, batch_id):
        with get_connection() as conn:
            key=f'utide:mail-research:{actor}:{mailbox}:{batch_id}'
            acquired=conn.execute('SELECT pg_try_advisory_lock(hashtextextended(%s,0))',(key,)).fetchone()[0]
            conn.commit()
            try:
                if not acquired: raise ValueError('该名单正在调查，请查看进度。')
                yield
            finally:
                if acquired: conn.execute('SELECT pg_advisory_unlock(hashtextextended(%s,0))',(key,))

    def start_or_get(self, actor, mailbox, batch):
        bid=str(batch['id'])
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT id,actor_userid,mailbox FROM mail_batches
                WHERE id=%s AND actor_userid=%s AND mailbox=%s FOR UPDATE''',(bid,actor,mailbox))
            if not cur.fetchone(): raise HTTPException(404,'未找到本人名单批次')
            cur.execute('SELECT * FROM mail_research_jobs WHERE batch_id=%s',(bid,))
            job=cur.fetchone()
            if job:return dict(job),False
            job_id=str(uuid.uuid4())
            cur.execute('''INSERT INTO mail_research_jobs(id,batch_id,actor_userid,mailbox,state)
                VALUES(%s,%s,%s,%s,'queued') RETURNING *''',(job_id,bid,actor,mailbox))
            job=dict(cur.fetchone())
            for item in batch['items']:
                name=(item.get('input') or {}).get('company_name','').strip()
                state='queued' if name else 'skipped'
                error='' if name else '缺少公司名称，无法调查。'
                cur.execute('''INSERT INTO mail_research_job_items(job_id,batch_item_id,state,error)
                    VALUES(%s,%s,%s,%s)''',(job_id,item['id'],state,error))
            return job,True

    def get(self,actor,mailbox,batch_id):
        try:uuid.UUID(str(batch_id))
        except (ValueError,TypeError,AttributeError):raise HTTPException(400,'批次编号无效') from None
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT j.* FROM mail_research_jobs j JOIN mail_batches b ON b.id=j.batch_id
                WHERE j.batch_id=%s AND j.actor_userid=%s AND j.mailbox=%s
                AND b.actor_userid=%s AND b.mailbox=%s''',(str(batch_id),actor,mailbox,actor,mailbox))
            job=cur.fetchone()
            if not job:raise HTTPException(404,'未找到本人名单调查任务')
            cur.execute('''SELECT ji.batch_item_id AS id,i.row_number,i.input->>'company_name' AS company_name,
                i.input->>'website' AS website,i.input->>'business_purpose' AS business_purpose,
                i.input->'target_roles' AS target_roles,i.input->>'country' AS country,ji.state,ji.evidence,ji.error
                FROM mail_research_job_items ji JOIN mail_batch_items i ON i.id=ji.batch_item_id
                JOIN mail_batches b ON b.id=i.batch_id
                WHERE ji.job_id=%s AND b.actor_userid=%s AND b.mailbox=%s ORDER BY i.row_number''',
                (job['id'],actor,mailbox))
            return dict(job,items=[dict(row) for row in cur.fetchall()])

    def set_job(self,actor,mailbox,batch_id,state):
        if state not in {'queued','running','completed','partial','failed'}:raise ValueError('非法调查任务状态')
        with get_connection() as conn:
            cur=conn.execute('''UPDATE mail_research_jobs SET state=%s,updated_at=NOW(),
                completed_at=CASE WHEN %s IN ('completed','partial','failed') THEN NOW() ELSE completed_at END
                WHERE batch_id=%s AND actor_userid=%s AND mailbox=%s''',(state,state,str(batch_id),actor,mailbox))
            if cur.rowcount!=1:raise ValueError('调查任务不存在')

    def set_item(self,actor,mailbox,batch_id,item_id,state,evidence=None,error=''):
        if state not in {'queued','running','completed','not_found','skipped','failed'}:raise ValueError('非法调查行状态')
        with get_connection() as conn:
            cur=conn.execute('''UPDATE mail_research_job_items ji SET state=%s,evidence=%s,error=%s,updated_at=NOW()
                FROM mail_research_jobs j WHERE ji.job_id=j.id AND j.batch_id=%s AND j.actor_userid=%s
                AND j.mailbox=%s AND ji.batch_item_id=%s''',
                (state,Jsonb(evidence) if evidence is not None else None,error,str(batch_id),actor,mailbox,item_id))
            if cur.rowcount!=1:raise ValueError('调查行不存在')

