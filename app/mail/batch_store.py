"""PostgreSQL batch state; all public accesses are scoped to actor AND mailbox."""
from contextlib import contextmanager
import uuid
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.db import get_connection


class BatchStore:
    @contextmanager
    def lock(self, actor, mailbox, batch_id, wait=False):
        # Session lock survives intermediate row commits; automatically released on worker death.
        with get_connection() as conn:
            key=f'utide:mail-batch:{actor}:{mailbox}:{batch_id}'
            if wait:
                conn.execute("SET lock_timeout='5s'")
                conn.execute('SELECT pg_advisory_lock(hashtextextended(%s,0))',(key,))
                acquired=True
            else:
                acquired=conn.execute('SELECT pg_try_advisory_lock(hashtextextended(%s,0))',(key,)).fetchone()[0]
            conn.commit()
            try:
                if not acquired: raise ValueError('批次正在处理，请稍后查看状态。')
                yield
            finally:
                if acquired: conn.execute('SELECT pg_advisory_unlock(hashtextextended(%s,0))',(key,))

    def find_by_file(self, actor, mailbox, file_hash, sheet=None):
        with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            query='''SELECT id FROM mail_batches WHERE actor_userid=%s AND mailbox=%s
                AND file_hash=%s'''
            args=[actor,mailbox,file_hash]
            if sheet is not None:
                query+=' AND sheet=%s'
                args.append(sheet)
            query+=' ORDER BY created_at DESC LIMIT 1'
            cur.execute(query,args)
            row=cur.fetchone()
            return str(row['id']) if row else None

    def create(self, actor, mailbox, filename, preview):
        with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            batch_id=str(uuid.uuid4())
            cur.execute('''INSERT INTO mail_batches(id,actor_userid,mailbox,filename,sheet,file_hash)
                VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(actor_userid,mailbox,file_hash,sheet) DO NOTHING RETURNING id''',
                (batch_id,actor,mailbox,filename,preview['sheet'],preview['file_hash']))
            row=cur.fetchone()
            if not row:
                cur.execute('SELECT id FROM mail_batches WHERE actor_userid=%s AND mailbox=%s AND file_hash=%s AND sheet=%s',
                            (actor,mailbox,preview['file_hash'],preview['sheet']))
                return str(cur.fetchone()['id'])
            for item in preview['rows']:
                cur.execute('''INSERT INTO mail_batch_items(batch_id,row_number,input,state,error)
                    VALUES(%s,%s,%s,%s,%s)''',(batch_id,item['row_number'],Jsonb(item['input']),item['state'],item['error']))
            return batch_id

    def get(self, actor, mailbox, batch_id):
        try: uuid.UUID(str(batch_id))
        except (ValueError,TypeError,AttributeError):
            value=str(batch_id)[:36]
            raise HTTPException(400,f'批次编号必须是系统返回的 UUID；当前传入的“{value}”不是批次编号（文件名或测试标签不算）。请先用 import_file 把本人已上传的 XLSX 名单转成批次，再使用返回的 batch_id，或先查询批次状态。') from None
        with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM mail_batches WHERE id=%s AND actor_userid=%s AND mailbox=%s',(batch_id,actor,mailbox))
            batch=cur.fetchone()
            if not batch: raise HTTPException(404,'未找到本人邮件批次')
            cur.execute('SELECT * FROM mail_batch_items WHERE batch_id=%s ORDER BY row_number',(batch_id,))
            return dict(batch,items=[dict(r) for r in cur.fetchall()])

    def edit(self, actor, mailbox, batch_id, item_id, version, subject, body, exclude=False):
        with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT id FROM mail_batches WHERE id=%s AND actor_userid=%s AND mailbox=%s
                AND state NOT IN ('generating','saving') FOR UPDATE''',(batch_id,actor,mailbox))
            if not cur.fetchone(): raise ValueError('批次正在处理或不存在。')
            cur.execute('''UPDATE mail_batch_items i SET subject=%s,body=%s,state=%s,action_id=NULL,version=version+1,updated_at=NOW()
                FROM mail_batches b WHERE i.batch_id=b.id AND b.id=%s AND b.actor_userid=%s AND b.mailbox=%s
                AND i.id=%s AND i.version=%s AND i.state IN ('ready','suggested','excluded','failed') RETURNING i.id''',
                (subject,body,'excluded' if exclude else 'suggested',batch_id,actor,mailbox,item_id,version))
            if not cur.fetchone(): raise ValueError('该行尚未生成建议稿，或已被其他操作更新；请重新查看批次后再提交。')
            cur.execute("UPDATE mail_batches SET state='ready',confirmation=NULL,snapshot=NULL,expires_at=NULL,updated_at=NOW() WHERE id=%s",(batch_id,))

    def set_batch(self, actor, mailbox, batch_id, state, snapshot=None, confirmation=None, binding_hash=None):
        with get_connection() as conn:
            conn.execute('''UPDATE mail_batches SET state=%s,snapshot=%s,confirmation=%s,binding_hash=%s,
                expires_at=CASE WHEN %s='review' THEN NOW()+INTERVAL '10 minutes'
                  WHEN %s::text IS NULL THEN NULL ELSE expires_at END,updated_at=NOW()
                WHERE id=%s AND actor_userid=%s AND mailbox=%s''',
                (state,Jsonb(snapshot) if snapshot is not None else None,confirmation,binding_hash,state,confirmation,batch_id,actor,mailbox))

    def link_saved(self,actor,mailbox,batch_id,item_id,version,old_id,new_id,subject,body,steps):
        """CAS only the saved item's association; a failed link must never trigger another APPEND."""
        with get_connection() as conn:
            row=conn.execute('''UPDATE mail_batch_items i
                SET action_id=%s,subject=%s,body=%s,version=i.version+%s,
                    state='draft_created',error='',updated_at=NOW()
                FROM mail_batches b WHERE i.batch_id=b.id AND b.id=%s
                    AND b.actor_userid=%s AND b.mailbox=%s AND b.state NOT IN ('generating','saving')
                    AND i.id=%s AND i.version=%s AND i.action_id=%s
                    AND EXISTS (SELECT 1 FROM mail_pilot_actions a WHERE a.id=%s
                        AND a.actor_userid=b.actor_userid AND a.mailbox=b.mailbox AND a.state='draft_created')
                RETURNING i.id''',
                (new_id,subject,body,steps+1,batch_id,actor,mailbox,item_id,version,old_id,new_id)).fetchone()
            if not row:raise ValueError('草稿已保存，但批次关联已变化，请重新查询；不要重复保存。')

    def set_item(self, actor, mailbox, batch_id, item_id, **values):
        allowed={'state','error','target_id','subject','body','facts_version','action_id'}
        if not values or set(values)-allowed: raise ValueError('非法行状态字段')
        # Column names are from the fixed allowlist, never caller-provided SQL.
        assignments=','.join(k+'=%s' for k in values)
        with get_connection() as conn:
            result=conn.execute(f'''UPDATE mail_batch_items i SET {assignments},updated_at=NOW()
                FROM mail_batches b WHERE i.batch_id=b.id AND b.id=%s AND b.actor_userid=%s
                AND b.mailbox=%s AND i.id=%s''',(*values.values(),batch_id,actor,mailbox,item_id))
            if result.rowcount!=1: raise ValueError('批次行不存在。')

    def claim_confirmation(self, actor, mailbox, digest):
        with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''UPDATE mail_batches SET state='saving',updated_at=NOW()
                WHERE actor_userid=%s AND mailbox=%s AND confirmation=%s
                AND state='review' AND expires_at>NOW() RETURNING *''',(actor,mailbox,digest))
            row=cur.fetchone()
            return dict(row) if row else None

    def find_confirmation(self, actor, mailbox, digest):
        with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM mail_batches WHERE actor_userid=%s AND mailbox=%s AND confirmation=%s',
                        (actor,mailbox,digest))
            row=cur.fetchone()
            return dict(row) if row else None
