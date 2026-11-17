"""PostgreSQL persistence for the opt-in mail pilot. No mailbox credentials here."""
import hashlib
import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.db import get_connection
from app.leads.store import canonical, own_lead, message_identity


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


class MailStore:
    @contextmanager
    def execution_lock(self,p,mailbox,action_id):
        key=f'utide:draft-execution:{p.userid}:{mailbox}:{action_id}'
        with get_connection() as conn:
            acquired=conn.execute('SELECT pg_try_advisory_lock(hashtextextended(%s,0))',(key,)).fetchone()[0]
            conn.commit()
            try:
                yield bool(acquired)
            finally:
                if acquired:conn.execute('SELECT pg_advisory_unlock(hashtextextended(%s,0))',(key,))

    def reconcile_receipt(self,p,mailbox,action_id,receipt):
        with get_connection() as conn:
            return conn.execute('''UPDATE mail_pilot_actions SET state='draft_created',result=%s,updated_at=NOW()
                WHERE id=%s AND actor_userid=%s AND mailbox=%s
                AND state IN ('creating','outcome_unknown')''',
                (json.dumps(receipt),action_id,p.userid,mailbox)).rowcount==1

    def target_snapshot(self, p, kind, target_id):
        if kind not in {'lead', 'customer','business_lead'} or not isinstance(target_id, int) or target_id < 1:
            raise ValueError('请选择明确客户或线索。')
        with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            converted=False
            if kind == 'business_lead':
                row=own_lead(cur,p,target_id)
                p.require('crm','read',p.salesperson_id)
                converted=row['status']=='converted'
                cur.execute('SELECT email FROM lead_contacts WHERE lead_id=%s',(target_id,))
                addresses=[r['email'] for r in cur.fetchall()]
                blocked=row['do_not_contact'] or row['status']=='closed'
                cur.execute("SELECT 1 FROM customer_email_interactions WHERE direction='outbound' AND (business_lead_id=%s OR lead_id=%s) LIMIT 1",(target_id,row['screening_id']))
                contacted=cur.fetchone() is not None
                name,owner=row['company_name'],p.salesperson_id
            elif kind == 'lead':
                cur.execute('SELECT * FROM lead_screening_results WHERE id=%s', (target_id,))
                row = cur.fetchone()
                if not row:
                    raise HTTPException(404, '未找到可访问目标')
                p.require('ai_crm', 'read', row['outreach_owner_userid'])
                # Pilot requires personal ownership even when caller has broad admin grants.
                if row['outreach_owner_userid'] != p.userid:
                    raise HTTPException(404, '仅可操作本人目标')
                addresses = [row.get('contact_email') or '']
                blocked = bool(row['do_not_contact'])
                contacted = bool(row.get('email_send_count') or row.get('contacted_at'))
                name, owner = row['company_name'], row['outreach_owner_userid']
            else:
                cur.execute('SELECT * FROM customers WHERE id=%s', (target_id,))
                row = cur.fetchone()
                if not row:
                    raise HTTPException(404, '未找到可访问目标')
                p.require('crm', 'read', row['salesperson_userid'])
                if row['salesperson_userid'] != p.salesperson_id:
                    raise HTTPException(404, '仅可操作本人目标')
                cur.execute('SELECT email FROM contacts WHERE customer_id=%s', (target_id,))
                addresses = [r['email'] or '' for r in cur.fetchall()]
                blocked = row.get('status') in ('do_not_contact', 'blocked', '禁止触达')
                cur.execute('''SELECT 1 FROM customer_email_interactions m
                    LEFT JOIN leads l ON l.screening_id=m.lead_id
                    LEFT JOIN lead_conversions v ON v.state='applied' AND (v.lead_id=m.business_lead_id OR v.lead_id=l.id)
                    WHERE m.direction='outbound' AND (m.customer_id=%s OR v.customer_id=%s) LIMIT 1''',(target_id,target_id))
                contacted = cur.fetchone() is not None
                name, owner = row['customer_name'], row['salesperson_userid']
            addresses = sorted({a.strip().lower() for a in addresses if a.strip()})
            # Do not disclose matching other customers; only expose a suppression flag.
            cur.execute('''SELECT 1 FROM lead_screening_results WHERE do_not_contact
                AND LOWER(BTRIM(contact_email))=ANY(%s) LIMIT 1''', (addresses,))
            blocked = blocked or cur.fetchone() is not None
            cur.execute('SELECT 1 FROM leads l JOIN lead_contacts t ON t.lead_id=l.id WHERE l.do_not_contact AND t.email=ANY(%s) LIMIT 1',(addresses,))
            blocked=blocked or cur.fetchone() is not None
            resolved=canonical(cur,kind,target_id)
            if resolved!=(kind,target_id):
                current=self.target_snapshot(p,*resolved)
                blocked=blocked or current['blocked']
            return dict(kind=kind, id=target_id, owner=owner, addresses=addresses,
                        blocked=blocked, contacted=contacted, company_name=name,converted=converted,
                        canonical_target=list(resolved))

    def same_target(self,p,left,right):
        a=self.target_snapshot(p,*left)
        b=self.target_snapshot(p,*right)
        return a['canonical_target']==b['canonical_target']

    def match(self, p, sender, recipients, direction):
        addresses = recipients if direction == 'sent' else [sender]
        matches = set()
        with get_connection() as conn, conn.cursor() as cur:
            if ('ai_crm', 'read_own') in p.permissions or p.all('ai_crm', 'read'):
                cur.execute('''SELECT id FROM lead_screening_results WHERE outreach_owner_userid=%s
                    AND LOWER(BTRIM(contact_email))=ANY(%s)''', (p.userid, addresses))
                matches.update(('lead', r[0]) for r in cur.fetchall())
            if ('crm', 'read_own') in p.permissions or p.all('crm', 'read'):
                cur.execute('''SELECT l.id FROM leads l JOIN lead_contacts t ON t.lead_id=l.id
                    WHERE l.salesperson_userid=%s AND t.email=ANY(%s)''',(p.salesperson_id,addresses))
                matches.update(('business_lead',r[0]) for r in cur.fetchall())
                cur.execute('''SELECT DISTINCT c.id FROM customers c JOIN contacts t ON t.customer_id=c.id
                    WHERE c.salesperson_userid=%s AND LOWER(BTRIM(t.email))=ANY(%s)''', (p.salesperson_id, addresses))
                matches.update(('customer', r[0]) for r in cur.fetchall())
        resolved=set()
        for kind,target in matches:
            try:
                resolved.add(tuple(self.target_snapshot(p,kind,target)['canonical_target']))
            except HTTPException:
                return None,None
        return next(iter(resolved)) if len(resolved)==1 else (None,None)

    def match_thread(self, conn, p, mailbox, refs):
        if not refs:
            return None, None
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT DISTINCT lead_id,customer_id,business_lead_id FROM mail_pilot_messages
                WHERE actor_userid=%s AND mailbox=%s AND direction='sent' AND message_id=ANY(%s)
                AND (lead_id IS NOT NULL OR customer_id IS NOT NULL OR business_lead_id IS NOT NULL)''', (p.userid,mailbox,refs))
            rows = cur.fetchall()
            targets=set()
            for row in rows:
                if not self.message_visible(p,row): return None,None
                targets.add(canonical(cur,*message_identity(row)))
            return next(iter(targets)) if len(targets)==1 else (None,None)

    def propose(self, row):
        payload = row['payload']
        with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext('utide:mail-draft-proposals'))")
            cur.execute('''SELECT * FROM mail_pilot_actions WHERE actor_userid=%s AND mailbox=%s
                AND dedupe_hash=%s''', (row['actor_userid'], row['mailbox'], row['dedupe_hash']))
            existing = cur.fetchone()
            if existing and not (existing['state'] in ('cancelled','failed') or
                                  (existing['state'] == 'pending' and existing['expires_at'] < datetime.now(timezone.utc))):
                return dict(existing), False
            if existing:
                cur.execute("UPDATE mail_pilot_actions SET state='cancelled',dedupe_hash=%s,updated_at=NOW() WHERE id=%s",
                            ('retired:' + str(existing['id']), existing['id']))
            cur.execute('''SELECT id,state,actor_userid,payload FROM mail_pilot_actions
                WHERE actor_userid=%s AND mailbox=%s AND COALESCE(payload->>'reply_id','')=%s
                AND (state IN ('creating','draft_created','outcome_unknown') OR
                     (state='pending' AND expires_at>NOW()))''',
                (row['actor_userid'],row['mailbox'],str(payload.get('reply_id') or '')))
            active_rows=cur.fetchall()
            linked=payload.get('target_kind') is not None
            resolved=canonical(cur,payload['target_kind'],payload['target_id']) if linked and not payload.get('reply_id') else None
            for active in active_rows:
                other=active['payload']
                # A real mailbox reply is the same communication regardless of optional CRM association.
                if not payload.get('reply_id'):
                    if not linked or not other.get('target_kind') or not other.get('target_id'): continue
                    if canonical(cur,other['target_kind'],other['target_id'])!=resolved: continue
                if other.get('to','').strip().lower()!=payload.get('to','').strip().lower():
                    continue
                if str(active['id']) == payload.get('edit_id') and active['actor_userid'] == row['actor_userid'] and active['state'] == 'draft_created':
                    continue
                raise ValueError('此沟通已有待确认或已创建草稿；请修改原草稿或核对未明结果。')
            cur.execute('''INSERT INTO mail_pilot_actions
                (id,actor_userid,mailbox,token_hash,dedupe_hash,payload,target_hash,expires_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *''',
                (row['id'], row['actor_userid'], row['mailbox'], row['token_hash'], row['dedupe_hash'],
                 Jsonb(payload), row['target_hash'], row['expires_at']))
            return dict(cur.fetchone()), True

    def action(self, p, mailbox, digest):
        with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM mail_pilot_actions WHERE actor_userid=%s AND mailbox=%s AND token_hash=%s', (p.userid, mailbox, digest))
            row = cur.fetchone()
            return dict(row) if row else None

    def receipt_diagnostics(self, p, mailbox, digest):
        """Read-only evidence for a failed confirmation: counts and boolean matches only.
        Never deletes, cancels or retries; never returns another user's identity."""
        with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT state, count(*) AS n FROM mail_pilot_actions
                WHERE actor_userid=%s AND mailbox=%s GROUP BY state''', (p.userid, mailbox))
            states = {row['state']: row['n'] for row in cur.fetchall()}
            cur.execute('''SELECT state, actor_userid=%s AS own, expires_at<=NOW() AS expired
                FROM mail_pilot_actions WHERE token_hash=%s LIMIT 1''', (p.userid, digest))
            match = cur.fetchone()
            cur.execute('''SELECT count(*) AS n FROM mail_pilot_actions
                WHERE actor_userid=%s AND state='pending' AND expires_at>NOW()''', (p.userid,))
            pending = cur.fetchone()['n']
        return {'own_states': states, 'live_pending_rows': pending,
            'hash_matches_any_row': bool(match), 'hash_matches_own_mailbox': bool(match and match['own']),
            'matched_state': match['state'] if match else None,
            'matched_expired': bool(match['expired']) if match else None}

    def draft(self, p, mailbox, action_id):
        with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM mail_pilot_actions WHERE actor_userid=%s AND mailbox=%s AND id=%s', (p.userid, mailbox, action_id))
            row = cur.fetchone()
            if not row:
                raise HTTPException(404, '未找到本人草稿')
            return dict(row)

    def draft_links(self,actor,mailbox,action_ids):
        """Read-only, owner-scoped successor projection; never choose by timestamp."""
        if not action_ids:return {}
        if len(action_ids)>100:raise ValueError('草稿关联查询过多。')
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''WITH RECURSIVE chain AS (
                SELECT a.id AS root_id,a.id,a.state,a.payload->>'edit_id' AS parent_id,
                    0 AS depth,ARRAY[a.id] AS path
                FROM mail_pilot_actions a WHERE a.id=ANY(%s::uuid[])
                    AND a.actor_userid=%s AND a.mailbox=%s
                UNION ALL
                SELECT c.root_id,a.id,a.state,a.payload->>'edit_id',c.depth+1,c.path||a.id
                FROM chain c JOIN mail_pilot_actions a ON a.payload->>'edit_id'=c.id::text
                WHERE a.actor_userid=%s AND a.mailbox=%s AND c.depth<32 AND NOT a.id=ANY(c.path)
                    AND (a.state IN ('draft_created','creating','outcome_unknown')
                         OR (a.state='cancelled' AND a.result='replaced'))
            ) SELECT c.root_id,c.id,c.state,c.depth,
                jsonb_strip_nulls(jsonb_build_object('subject',a.payload->'subject',
                    'body',a.payload->'body','to',a.payload->'to')) AS payload
            FROM chain c JOIN mail_pilot_actions a ON a.id=c.id
            WHERE NOT EXISTS (SELECT 1 FROM chain child
                WHERE child.root_id=c.root_id AND child.parent_id=c.id::text)''',
                ([str(value) for value in action_ids],actor,mailbox,actor,mailbox))
            rows=cur.fetchall()
        grouped={str(root):[] for root in action_ids}
        for row in rows:grouped[str(row['root_id'])].append(row)
        result={}
        for root,leaves in grouped.items():
            if not leaves:result[root]=dict(id=None,state='missing',depth=0,payload={})
            elif len(leaves)!=1 or leaves[0]['depth']>=32:
                result[root]=dict(id=None,state='ambiguous',depth=0,payload={})
            else:
                row=leaves[0]
                result[root]=dict(id=str(row['id']),state=row['state'],depth=row['depth'],payload=row['payload'])
        return result

    def claim(self, p, mailbox, digest):
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute('''UPDATE mail_pilot_actions SET state='creating',updated_at=NOW()
                WHERE actor_userid=%s AND mailbox=%s AND token_hash=%s AND state='pending'
                AND expires_at>NOW() RETURNING id''', (p.userid, mailbox, digest))
            return cur.fetchone() is not None

    def finish(self, p, mailbox, digest, state, result):
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute('''UPDATE mail_pilot_actions SET state=%s,result=%s,updated_at=NOW()
                WHERE actor_userid=%s AND mailbox=%s AND token_hash=%s''', (state, result, p.userid, mailbox, digest))

    def mark_replaced(self, p, mailbox, action_id):
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute('''UPDATE mail_pilot_actions SET state='cancelled',result='replaced',updated_at=NOW()
                WHERE id=%s AND actor_userid=%s AND mailbox=%s AND state='draft_created' ''', (action_id, p.userid, mailbox))

    def cancel_pending(self, p, mailbox, action_id):
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute('''UPDATE mail_pilot_actions SET state='cancelled',updated_at=NOW()
                WHERE id=%s AND actor_userid=%s AND mailbox=%s AND state='pending' RETURNING id''',
                (action_id,p.userid,mailbox))
            return cur.fetchone() is not None

    def list_messages(self, p, mailbox, before_id=0):
        with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT id,subject,sender,direction,occurred_at,lead_id,customer_id,business_lead_id,match_status
                FROM mail_pilot_messages WHERE actor_userid=%s AND mailbox=%s AND (%s=0 OR id<%s)
                ORDER BY id DESC LIMIT 20''', (p.userid, mailbox, before_id, before_id))
            rows = [dict(r) for r in cur.fetchall()]
        return rows

    def message_visible(self, p, row):
        try:
            kind,target=message_identity(row)
            if kind:
                self.target_snapshot(p,kind,target)
            return True
        except HTTPException:
            return False

    def message(self, p, mailbox, message_id):
        with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM mail_pilot_messages WHERE actor_userid=%s AND mailbox=%s AND id=%s', (p.userid, mailbox, message_id))
            row = cur.fetchone()
        if not row:
            raise HTTPException(404, '未找到可访问邮件')
        return dict(row)

    def linked_replies(self,p,mailbox,message_id):
        """Own-mail evidence only; never mutates CRM or guesses by subject/sender."""
        if not message_id: return []
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT id,subject,sender,occurred_at,event_kind FROM mail_pilot_messages
                WHERE actor_userid=%s AND mailbox=%s AND direction='received'
                AND refs ? %s ORDER BY occurred_at DESC,id DESC LIMIT 20''',
                (p.userid,mailbox,message_id))
            return [dict(row) for row in cur.fetchall()]

    def request_sync(self, p, mailbox, folders, days,expected_database=None):
        since = (datetime.now(timezone.utc) - timedelta(days=days)).date() if days else None
        with get_connection() as conn, conn.cursor() as cur:
            if expected_database:
                cur.execute('SELECT current_database()')
                if cur.fetchone()[0]!=expected_database:
                    raise ValueError('历史导入目标数据库不一致，未修改任务。')
            cur.execute("SET LOCAL lock_timeout='3s'")
            cur.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',('mail-sync:'+mailbox,))
            for folder in folders:
                cur.execute('''INSERT INTO mail_pilot_sync(actor_userid,mailbox,folder,since_date,backfill,requested)
                    VALUES (%s,%s,%s,%s,TRUE,TRUE) ON CONFLICT(actor_userid,mailbox,folder)
                    DO UPDATE SET since_date=EXCLUDED.since_date,uidvalidity=NULL,last_uid=0,backfill=TRUE,requested=TRUE,last_error=NULL''',
                    (p.userid, mailbox, folder, since))
        # Trusted administrator history import only; replay is idempotent by mailbox UID.

    def status(self, p, mailbox):
        with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT folder,since_date,backfill,last_uid,synced_at,last_error FROM mail_pilot_sync
                WHERE actor_userid=%s AND mailbox=%s ORDER BY folder''', (p.userid, mailbox))
            sync = [dict(r) for r in cur.fetchall()]
            cur.execute('''SELECT id,state,created_at FROM mail_pilot_actions WHERE actor_userid=%s AND mailbox=%s
                ORDER BY created_at DESC LIMIT 20''', (p.userid, mailbox))
            return dict(sync=sync, drafts=[dict(r) for r in cur.fetchall()])
