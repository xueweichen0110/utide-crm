"""Durable owner-scoped send queue; SMTP outcomes remain in mail_send_actions."""
from contextlib import contextmanager
from datetime import datetime,timezone,timedelta
import uuid
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.db import get_connection

class SendBatchStore:
    def get(self,actor,address,job):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM mail_send_batches WHERE id=%s AND actor_userid=%s AND mailbox=%s',
                (str(job),actor,address));row=cur.fetchone()
            if not row:raise HTTPException(404,'未找到本人批量发送任务')
            return dict(row)
    def find(self,actor,address,key):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT * FROM mail_send_batches WHERE actor_userid=%s AND mailbox=%s AND request_hash=%s AND (expires_at>NOW() OR state IN ('queued','running','paused')) AND state<>'cancelled' ORDER BY created_at DESC LIMIT 1",(actor,address,key))
            row=cur.fetchone();return dict(row) if row else None
    def create(self,actor,address,key,digest,policy,source,items,state):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'utide:send-preview:{actor}:{address}:{key}',))
            cur.execute("SELECT * FROM mail_send_batches WHERE actor_userid=%s AND mailbox=%s AND request_hash=%s AND (expires_at>NOW() OR state IN ('queued','running','paused')) AND state<>'cancelled' ORDER BY created_at DESC LIMIT 1",(actor,address,key))
            existing=cur.fetchone()
            if existing:return dict(existing)
            cur.execute('''INSERT INTO mail_send_batches(id,actor_userid,mailbox,request_hash,approval_hash,
                policy_version,source_batch_id,items,state,expires_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING *''',
                (str(uuid.uuid4()),actor,address,key,digest,policy,source,Jsonb(items),state,
                 datetime.now(timezone.utc)+timedelta(minutes=30)))
            row=cur.fetchone()
            if row:return dict(row)
        return self.find(actor,address,key)
    def approve(self,actor,address,job,digest,grant_key):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT * FROM mail_send_batches WHERE id=%s AND actor_userid=%s
                AND mailbox=%s FOR UPDATE''',(str(job),actor,address));row=cur.fetchone()
            if not row:raise HTTPException(404,'未找到本人批量发送任务')
            if row['approval_hash']!=digest:raise ValueError('审核版本已变化')
            if row['state']!='review':return dict(row)
            if row['expires_at']<=datetime.now(timezone.utc):raise ValueError('审核预览过期')
            ids=[item['send_id'] for item in row['items']]
            deadline=datetime.now(timezone.utc)+timedelta(hours=4)
            cur.execute('''UPDATE mail_send_actions SET expires_at=%s WHERE id=ANY(%s::uuid[])
                AND actor_userid=%s AND mailbox=%s AND state='preview' RETURNING id''',(deadline,ids,actor,address))
            if len(cur.fetchall())!=len(ids):raise ValueError('部分草稿已被提交或状态变化')
            cur.execute('''UPDATE mail_send_batches SET state='queued',grant_key=%s,deadline=%s,updated_at=NOW()
                WHERE id=%s AND actor_userid=%s AND mailbox=%s RETURNING *''',
                (grant_key,deadline,str(job),actor,address))
            return dict(cur.fetchone())
    @contextmanager
    def lock(self,actor,address,job):
        with get_connection() as conn:
            key=f'utide:send-batch:{actor}:{address}:{job}'
            acquired=conn.execute('SELECT pg_try_advisory_lock(hashtextextended(%s,0))',(key,)).fetchone()[0]
            conn.commit()
            if not acquired:raise ValueError('批量任务已有执行者')
            try:yield
            finally:conn.execute('SELECT pg_advisory_unlock(hashtextextended(%s,0))',(key,))
    def state(self,actor,address,job,state,reason=''):
        with get_connection() as conn:
            conn.execute('''UPDATE mail_send_batches SET state=%s,reason=%s,updated_at=NOW()
                WHERE id=%s AND actor_userid=%s AND mailbox=%s AND state<>'cancelled' ''',
                (state,reason,str(job),actor,address))
    def cancel(self,actor,address,job):
        with get_connection() as conn:
            conn.execute("UPDATE mail_send_batches SET state='cancelled',reason='user_cancelled',updated_at=NOW() WHERE id=%s AND actor_userid=%s AND mailbox=%s AND state IN ('review','queued','running','paused')",(str(job),actor,address))
    def recover_status(self,actor,address,job):
        with get_connection() as conn:
            key=f'utide:send-batch:{actor}:{address}:{job}'
            if conn.execute('SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0))',(key,)).fetchone()[0]:
                conn.execute("UPDATE mail_send_batches SET state='paused',reason='worker_interrupted',updated_at=NOW() WHERE id=%s AND actor_userid=%s AND mailbox=%s AND state='running'",(str(job),actor,address))
    def drafts(self,actor,address,ids):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM mail_pilot_actions WHERE id=ANY(%s::uuid[]) AND actor_userid=%s AND mailbox=%s',
                (ids,actor,address));return {str(row['id']):dict(row) for row in cur.fetchall()}

    def pending_approved(self,policy):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT id,actor_userid,mailbox FROM mail_send_batches WHERE state='queued' AND grant_key IS NOT NULL AND policy_version=%s AND deadline>NOW() ORDER BY created_at",(policy,))
            return [dict(row) for row in cur.fetchall()]
