"""Short PostgreSQL transactions for sales leads. Never call mail or model providers."""
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.db import get_connection
from app.access_control import audit
from app.leads.service import name_key


class IntakeConflictError(ValueError):
    """Safe, actionable conflict reason; no mailbox contents or private IDs."""
    def __init__(self,code,message):
        self.code=code
        super().__init__(message)


def duplicate_notice(row):
    result = dict(message='该公司已存在。')
    owner_name = (row.get('owner_name') or '').strip()
    if row.get('owner') or owner_name:
        result['owner'] = owner_name or '负责人姓名未配置'
        return result
    result['owner'] = '未分配负责人'
    result['followup'] = ('已记录收到来信，回复性质待核对' if row.get('has_inbound') else
                          '已记录触达，暂未记录回复' if row.get('has_outbound') else
                          '尚未记录邮件触达；其他跟进状态未知')
    return result


def exact_duplicate_notices(cur, data):
    # A narrow registration-only disclosure, not a cross-owner detail/search API.
    cur.execute("""WITH matches AS (
        SELECT 'customer' AS kind,c.id,c.salesperson_userid AS owner,c.salesperson_name AS stored_name
        FROM customers c WHERE LOWER(REGEXP_REPLACE(BTRIM(c.customer_name),'\\s+',' ','g'))=%s
        UNION ALL
        SELECT 'business_lead',l.id,l.salesperson_userid,'' FROM leads l
        WHERE l.name_key=%s AND l.status<>'converted'
    ) SELECT m.owner,
        COALESCE(NULLIF(BTRIM(m.stored_name),''),
          (SELECT NULLIF(BTRIM(u.display_name),'') FROM agent_users u
           WHERE u.crm_salesperson_userid=m.owner ORDER BY u.wecom_userid LIMIT 1),'') AS owner_name,
        CASE WHEN NULLIF(BTRIM(m.owner),'') IS NULL AND NULLIF(BTRIM(m.stored_name),'') IS NULL THEN
          EXISTS(SELECT 1 FROM customer_email_interactions e WHERE
            ((m.kind='customer' AND e.customer_id=m.id) OR (m.kind='business_lead' AND e.business_lead_id=m.id)) AND e.direction='outbound') ELSE FALSE END AS has_outbound,
        CASE WHEN NULLIF(BTRIM(m.owner),'') IS NULL AND NULLIF(BTRIM(m.stored_name),'') IS NULL THEN
          EXISTS(SELECT 1 FROM customer_email_interactions e WHERE
            ((m.kind='customer' AND e.customer_id=m.id) OR (m.kind='business_lead' AND e.business_lead_id=m.id)) AND e.direction='inbound') ELSE FALSE END AS has_inbound
        FROM matches m ORDER BY m.kind,m.id LIMIT 51""", (data['name_key'],data['name_key']))
    rows=cur.fetchall()
    notices=[]
    for row in rows[:50]:
        notice=duplicate_notice(row)
        if notice not in notices: notices.append(notice)
    return dict(items=notices, truncated=len(rows)>50)


def fuzzy_candidates(cur, data, excluded_customer_ids=(),excluded_lead_ids=(),customer_only=False):
    # pg_trgm uses an indexable deterministic shortlist; no model or full-table Python scan.
    cur.execute("SET LOCAL pg_trgm.similarity_threshold = 0.3")
    if customer_only:
        cur.execute("""SELECT 'customer' AS kind,id,customer_name AS name,
            similarity(LOWER(customer_name),%s) AS score FROM customers
            WHERE LOWER(customer_name) %% %s AND NOT (id = ANY(%s::bigint[]))
            ORDER BY score DESC,id LIMIT 11""",(data['name_key'],data['name_key'],list(excluded_customer_ids)))
    else:
        cur.execute("""SELECT kind,id,name,score FROM (
        SELECT 'customer' AS kind,id,customer_name AS name,
          similarity(LOWER(customer_name),%s) AS score FROM customers
          WHERE LOWER(customer_name) %% %s AND NOT (id = ANY(%s::bigint[]))
        UNION ALL
        SELECT 'business_lead',id,company_name,similarity(name_key,%s)
          FROM leads WHERE name_key %% %s AND status<>'converted' AND NOT (id = ANY(%s::bigint[]))
        ) candidates ORDER BY score DESC,kind,id LIMIT 11""", (data['name_key'],data['name_key'],list(excluded_customer_ids),data['name_key'],data['name_key'],list(excluded_lead_ids)))
    rows=cur.fetchall()
    private={}
    public=[]
    for row in rows[:10]:
        if name_key(row['name'])==data['name_key']: continue
        ref=secrets.token_urlsafe(18)
        private[ref]=dict(kind=row['kind'],id=row['id'],name=row['name'])
        public.append(dict(candidate_ref=ref,company_name=row['name'],similarity_score=row['score'],match='疑似同一公司，请人工核对'))
    return private,dict(items=public,truncated=len(rows)>10)


def registration_lock(cur):
    # ponytail: one short registration lock; shard only after measured contention.
    cur.execute("SELECT pg_advisory_xact_lock(hashtext('utide:crm-registration'))")


def decide(p,data,matches):
    targets=set()
    for m in matches:
        if m.get('blocked') or (m.get('owner')!=p.salesperson_id and not p.all('crm','write')) or name_key(m['name'])!=data['name_key']:
            return dict(stage='needs_review')
        targets.add((m['kind'],m['id']))
    if len(targets)>1:
        return dict(stage='needs_review')
    if not targets:
        return dict(stage='new')
    kind,target=next(iter(targets))
    if not any(m.get('email_match') or m.get('host_match') for m in matches):
        return dict(stage='needs_review')
    return dict(stage='customer_ready' if kind=='customer' else 'lead_ready',target_kind=kind,target_id=target)


def canonical(cur,kind,target_id):
    """Mapping only; callers must authorize the resolved target before returning data."""
    if kind=='lead':
        cur.execute('SELECT id FROM leads WHERE screening_id=%s',(target_id,))
        row=cur.fetchone()
        if row:
            kind,target_id='business_lead',row['id']
    if kind=='business_lead':
        cur.execute("SELECT customer_id FROM lead_conversions WHERE lead_id=%s AND state='applied'",(target_id,))
        row=cur.fetchone()
        if row:
            return 'customer',row['customer_id']
    return kind,target_id


def own_lead(cur,p,target_id,lock=False):
    cur.execute('SELECT * FROM leads WHERE id=%s'+(' FOR UPDATE' if lock else ''),(target_id,))
    row=cur.fetchone()
    if not row:
        raise HTTPException(404,'未找到本人线索')
    kind,target=canonical(cur,'business_lead',target_id)
    owner=row['salesperson_userid']
    if kind=='customer':
        cur.execute('SELECT salesperson_userid FROM customers WHERE id=%s',(target,))
        customer=cur.fetchone()
        owner=customer['salesperson_userid'] if customer else None
    if not owner or owner!=p.salesperson_id:
        raise HTTPException(404,'未找到本人线索')
    return dict(row)


def find_matches(cur,p,data,diagnostics=None):
    key,email=data['name_key'],data.get('email') or '__no_email__'
    host=data.get('website_host') or '__no_host__'
    host=host.removeprefix('www.')
    email_host=email.rsplit('@',1)[-1]
    if email_host in {'gmail.com','outlook.com','hotmail.com','qq.com','163.com','126.com','yahoo.com','icloud.com','foxmail.com'}:
        email_host='__public_mail__'
    like='%'+key.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%' if len(key)>2 else key
    cur.execute('''SELECT DISTINCT l.id,l.company_name AS name,
        COALESCE(c.salesperson_userid,l.salesperson_userid) AS owner,l.do_not_contact AS blocked,
        l.status,l.screening_id,l.candidate_id,v.customer_id
        ,EXISTS(SELECT 1 FROM lead_contacts known WHERE known.lead_id=l.id AND known.email=%s) AS email_match
        ,(REPLACE(l.website_host,'www.','')=%s OR EXISTS(SELECT 1 FROM lead_contacts known
            WHERE known.lead_id=l.id AND LOWER(split_part(known.email,'@',2)) IN (%s,%s))) AS host_match
        FROM leads l LEFT JOIN lead_contacts t ON t.lead_id=l.id
        LEFT JOIN lead_conversions v ON v.lead_id=l.id AND v.state='applied'
        LEFT JOIN customers c ON c.id=v.customer_id
        WHERE l.name_key LIKE %s OR t.email=%s OR REPLACE(l.website_host,'www.','')=%s
        OR LOWER(split_part(t.email,'@',2)) IN (%s,%s) LIMIT 51''',
        (email,host,host,email_host,like,email,host,host,email_host))
    leads=[dict(r) for r in cur.fetchall()]
    matches=[]
    for row in leads:
        row['kind']='customer' if row['customer_id'] else 'business_lead'
        row['business_id']=row['id']
        if row['customer_id']: row['id']=row['customer_id']
        row['blocked']=row['blocked'] or row['status']=='closed'
        matches.append(row)
    cur.execute('''SELECT DISTINCT c.id,c.customer_name AS name,c.salesperson_userid AS owner,
        c.status IN ('do_not_contact','blocked','禁止触达') AS blocked,
        (LOWER(BTRIM(t.email))=%s) AS email_match
        FROM customers c LEFT JOIN contacts t ON t.customer_id=c.id
        WHERE LOWER(REGEXP_REPLACE(BTRIM(c.customer_name),'\\s+',' ','g')) LIKE %s
        OR LOWER(BTRIM(t.email))=%s OR LOWER(split_part(t.email,'@',2)) IN (%s,%s)
        LIMIT 51''',(email,like,email,host,email_host))
    matches.extend(dict(r,kind='customer') for r in cur.fetchall())
    cur.execute('''SELECT id,company_name,contact_email,outreach_owner_userid,do_not_contact
        FROM lead_screening_results WHERE LOWER(REGEXP_REPLACE(BTRIM(company_name),'\\s+',' ','g')) LIKE %s
        OR LOWER(BTRIM(contact_email))=%s LIMIT 51''',('% '+like.removeprefix('%').removesuffix('%')+' %',email))
    sources=[]
    for row in cur.fetchall():
        if row['do_not_contact']: return None,[]
        if any(m.get('screening_id')==row['id'] for m in matches): continue
        allowed=(row['outreach_owner_userid']==p.userid and not row['do_not_contact']
                 and name_key(row['company_name'])==key and (row['contact_email'] or '').strip().lower()==email
                 and (('ai_crm','read_own') in p.permissions or p.all('ai_crm','read')))
        if not allowed:
            if diagnostics is not None:
                diagnostics.update(code='screening_review_required',message='公司名或联系人邮箱命中筛选线索，请CRM管理员在筛选线索中核对主体和归属。')
            return None,[]
        sources.append(row['id'])
    cur.execute('''SELECT id,crm_customer_id FROM customer_candidates WHERE
        LOWER(REGEXP_REPLACE(BTRIM(customer_name),'\\s+',' ','g')) LIKE %s LIMIT 51''',(like,))
    for row in cur.fetchall():
        if any(m.get('candidate_id')==row['id'] or (row['crm_customer_id'] and m['kind']=='customer' and m['id']==row['crm_customer_id']) for m in matches):
            continue
        # Candidates have no trustworthy sales owner: require explicit reconciliation.
        if diagnostics is not None:
            diagnostics.update(code='candidate_review_required',message='公司名命中尚未确认关联的客户候选，请CRM管理员按公司名在候选池核对。')
        return None,[]
    if len(matches)>50 or len(sources)>1: return None,[]
    # Only minimal conflict evidence, never another mailbox's subject or body.
    cur.execute('''SELECT DISTINCT actor_userid,lead_id,customer_id,business_lead_id
        FROM customer_email_interactions WHERE LOWER(BTRIM(sender_email))=%s
        OR EXISTS(SELECT 1 FROM unnest(recipient_emails) AS a WHERE LOWER(BTRIM(a))=%s) LIMIT 51''',(email,email))
    history=cur.fetchall()
    identities={(m['kind'],m['id']) for m in matches}
    identities.update(('lead',i) for i in sources)
    def history_block(code,message):
        if diagnostics is not None:diagnostics.update(code=code,message=message)
        return None,[]
    for row in history:
        kind,target=message_identity(row)
        if kind:
            kind,target=canonical(cur,kind,target)
        if not kind:
            if diagnostics is not None:diagnostics['history_note']='该邮箱有尚未关联客户或线索的历史邮件。历史往来可供跟进参考。'
            continue
        # Mail actor and CRM owner are distinct identity domains. Honor CRM
        # cross-owner grants; never infer admin authority from account names.
        if row['actor_userid']!=p.userid and not p.all('crm','write'):
            return history_block('history_owner_conflict','联系人邮箱出现在其他人员的历史邮件中，触发跨人员录入限制。请CRM管理员按邮箱核对往来和归属。')
        if (kind,target) not in identities:
            return history_block('history_target_conflict','历史邮件已关联其他客户或线索；请核对已有对象并使用原客户编号，或先完成线索转客户。')
    if len(history)>50:return history_block('history_limit','该邮箱匹配的历史关联记录过多，请CRM管理员先核对关联范围。')
    return matches,sources


def message_identity(row):
    for field,kind in (('business_lead_id','business_lead'),('lead_id','lead'),('customer_id','customer')):
        if row.get(field): return kind,row[field]
    return None,None


def guard_customer_creation(cur,p,company,email='',diagnostics=None):
    """Global customer-only identity check under the shared registration lock."""
    registration_lock(cur)
    with cur.connection.cursor(row_factory=dict_row) as reader:
        reader.execute('''SELECT DISTINCT c.id,c.customer_name,c.salesperson_userid
            FROM customers c LEFT JOIN contacts t ON t.customer_id=c.id
            WHERE LOWER(REGEXP_REPLACE(BTRIM(c.customer_name),'\\s+',' ','g'))=%s
            OR (%s<>'' AND LOWER(BTRIM(t.email))=%s) LIMIT 2''',
            (name_key(company),(email or '').strip().lower(),(email or '').strip().lower()))
        rows=reader.fetchall()
    if not rows:return None
    if len(rows)==1 and name_key(rows[0]['customer_name'])==name_key(company):
        if rows[0]['salesperson_userid']==p.salesperson_id or p.all('crm','write'):
            return rows[0]['id']
    raise IntakeConflictError('existing_customer','客户表已有匹配记录，请核实已有客户；也可明确选择将本次资料保存为本人线索。')


def guard_customer_intake(cur,p,company,email='',diagnostics=None):
    registration_lock(cur)
    data=dict(name_key=name_key(company),email=(email or '').strip().lower())
    diagnostics={} if diagnostics is None else diagnostics
    with cur.connection.cursor(row_factory=dict_row) as reader:
        matches,sources=find_matches(reader,p,data,diagnostics=diagnostics)
    outcome=decide(p,data,matches) if matches is not None else dict(stage='needs_review')
    # Existing intake explicitly addresses a uniquely owned customer by name.
    if (not email and matches and all(m['kind']=='customer' and (m.get('owner')==p.salesperson_id or p.all('crm','write'))
            and name_key(m['name'])==data['name_key'] and not m.get('blocked') for m in matches)
            and len({m['id'] for m in matches})==1):
        outcome=dict(stage='customer_ready',target_id=matches[0]['id'])
    if sources or outcome['stage'] not in ('new','customer_ready'):
        if diagnostics.get('message'):raise IntakeConflictError(diagnostics['code'],diagnostics['message'])
        if sources:raise IntakeConflictError('lead_conversion_required','已匹配筛选线索，请先核对并完成线索转客户，再按客户编号补录。')
        if matches is None:raise IntakeConflictError('reconciliation_required','已匹配待核对的线索或客户候选，请CRM管理员核对关联，不要重复新建。')
        if any(m.get('blocked') for m in matches):raise IntakeConflictError('do_not_contact','匹配对象已关闭或禁止触达，请先由管理员核对状态；本次未录入。')
        if any(m.get('owner')!=p.salesperson_id for m in matches) and not p.all('crm','write'):
            raise IntakeConflictError('customer_owner_conflict','匹配客户或线索属于其他销售，当前账号无权写入；请原负责人或CRM管理员处理。')
        if len({(m['kind'],m['id']) for m in matches})>1:
            raise IntakeConflictError('ambiguous_target','匹配到多个客户或线索，请先选择唯一对象，已有客户请用客户编号补录。')
        if any(m['kind']=='business_lead' and name_key(m['name'])==data['name_key'] for m in matches):
            raise IntakeConflictError('lead_conversion_required','该公司已有销售线索，请在原线索补充资料；转为客户需先完成线索转客户，不要重新新建客户。')
        raise IntakeConflictError('identity_conflict','公司名与邮箱匹配的客户或线索不一致，请核对公司主体及已有对象后重新预览。')
    return outcome.get('target_id')


class LeadStore:
    def search(self,p,q):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT id,company_name,status,do_not_contact FROM leads
                WHERE salesperson_userid=%s AND status<>'converted' AND company_name ILIKE %s
                ORDER BY id DESC LIMIT 20''',(p.salesperson_id,'%'+q+'%'))
            return [dict(r) for r in cur.fetchall()]

    def propose_registration(self,p,data,digest):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            notices=exact_duplicate_notices(cur,data)
            candidates,public=fuzzy_candidates(cur,data)
            payload={**data,"duplicate_candidates":candidates}
            notices["fuzzy_candidates"]=public
            cur.execute("""INSERT INTO crm_lead_registration_previews(token_hash,actor_userid,salesperson_userid,payload,expires_at)
                VALUES(%s,%s,%s,%s,%s)""", (digest,p.userid,p.salesperson_id,Jsonb(payload),datetime.now(timezone.utc)+timedelta(minutes=10)))
            return notices

    def confirm_duplicate(self,p,digest,ref):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM crm_lead_registration_previews WHERE token_hash=%s AND actor_userid=%s',(digest,p.userid))
            preview=cur.fetchone()
            if not preview: raise HTTPException(404,'未找到本人预览')
            if preview['salesperson_userid']!=p.salesperson_id: raise HTTPException(403,'销售归属已变化')
            if preview['expires_at']<=datetime.now(timezone.utc): raise ValueError('预览已过期，请重新查重')
            candidate=preview['payload'].get('duplicate_candidates',{}).get(ref)
            if not candidate: raise HTTPException(404,'候选不属于本次预览')
            if candidate['kind']=='customer':
                cur.execute('SELECT customer_name AS name FROM customers WHERE id=%s',(candidate['id'],))
            else:
                cur.execute("SELECT company_name AS name FROM leads WHERE id=%s AND status<>'converted'",(candidate['id'],))
            current=cur.fetchone()
            if not current or name_key(current['name'])!=name_key(candidate['name']):
                raise ValueError('候选已变化，请重新查重')
            notices=exact_duplicate_notices(cur,dict(name_key=name_key(current['name'])))
            audit(p.userid,'crm','duplicate_owner_notice','success',secrets.token_hex(16),conn)
            return notices

    def confirm_registration(self,p,digest):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM crm_lead_registration_previews WHERE token_hash=%s AND actor_userid=%s FOR UPDATE',(digest,p.userid))
            row=cur.fetchone()
            if not row: raise HTTPException(404,'未找到本人录入确认')
            if row['salesperson_userid']!=p.salesperson_id: raise HTTPException(403,'销售归属已变化，请重新预览')
            if row['result'] is not None: return row['result']
            if row['expires_at']<=datetime.now(timezone.utc): raise ValueError('录入预览已过期')
            result=self._ensure(cur,conn,p,row['payload'])
            cur.execute('UPDATE crm_lead_registration_previews SET result=%s WHERE token_hash=%s',(Jsonb(result),digest))
            return result

    def ensure(self,p,data):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            return self._ensure(cur,conn,p,data)

    def _ensure(self,cur,conn,p,data):
        registration_lock(cur)
        matches,sources=find_matches(cur,p,data)
        if matches is None: return dict(stage='needs_review')
        result=decide(p,data,matches)
        if result['stage']=='needs_review': return result
        if result['stage']=='customer_ready':
            cur.execute('SELECT 1 FROM contacts WHERE customer_id=%s AND LOWER(BTRIM(email))=%s',
                        (result['target_id'],data['email']))
            return result if cur.fetchone() else dict(stage='needs_review')
        if result['stage']=='new':
            cur.execute('''INSERT INTO leads(company_name,name_key,website,website_host,source,salesperson_userid,created_by,screening_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id''',
                (data['company_name'],data['name_key'],data['website'],data['website_host'],data['source'],p.salesperson_id,p.userid,sources[0] if sources else None))
            target_id=cur.fetchone()['id']
        else: target_id=result['target_id']
        if data['email']:
            cur.execute('''INSERT INTO lead_contacts(lead_id,contact_name,email,source) VALUES(%s,%s,%s,%s)
            ON CONFLICT(lead_id,email) DO NOTHING''',(target_id,data['contact_name'],data['email'],data['source']))
        audit(p.userid,'crm','lead_ensure','success',secrets.token_hex(16),conn)
        return dict(stage='lead_ready',target_kind='business_lead',target_id=target_id)

    def _snapshot(self,cur,p,lead_id):
        row=own_lead(cur,p,lead_id,lock=True)
        cur.execute('SELECT id,contact_name,email,source FROM lead_contacts WHERE lead_id=%s ORDER BY id',(lead_id,))
        contacts=[dict(r) for r in cur.fetchall()]
        if row['screening_id']:
            cur.execute('SELECT 1 FROM lead_screening_results WHERE id=%s AND do_not_contact',(row['screening_id'],))
            row['do_not_contact']=row['do_not_contact'] or cur.fetchone() is not None
        digest=hashlib.sha256(json.dumps([row,contacts],sort_keys=True,default=str).encode()).hexdigest()
        return row,contacts,digest

    def propose_conversion(self,p,lead_id,reason,digest):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            registration_lock(cur)
            row,contacts,snapshot=self._snapshot(cur,p,lead_id)
            if row['status']!='active' or row['do_not_contact'] or not contacts:
                raise ValueError('仅可转化有效且有联系人的未转化线索。')
            cur.execute('''INSERT INTO lead_conversions(lead_id,actor_userid,token_hash,snapshot_hash,reason,expires_at,state)
                VALUES(%s,%s,%s,%s,%s,%s,'pending') ON CONFLICT(lead_id) DO UPDATE SET
                actor_userid=EXCLUDED.actor_userid,token_hash=EXCLUDED.token_hash,snapshot_hash=EXCLUDED.snapshot_hash,
                reason=EXCLUDED.reason,expires_at=EXCLUDED.expires_at WHERE lead_conversions.state='pending' ''',
                (lead_id,p.userid,digest,snapshot,reason,datetime.now(timezone.utc)+timedelta(minutes=10)))
            return dict(company_name=row['company_name'],contact_count=len(contacts))

    def convert(self,p,digest):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            registration_lock(cur)
            cur.execute('SELECT * FROM lead_conversions WHERE token_hash=%s AND actor_userid=%s FOR UPDATE',(digest,p.userid))
            action=cur.fetchone()
            if not action: raise HTTPException(404,'未找到本人转化确认')
            row,contacts,snapshot=self._snapshot(cur,p,action['lead_id'])
            if action['state']=='applied': return dict(customer_id=action['customer_id'])
            if action['expires_at']<=datetime.now(timezone.utc) or snapshot!=action['snapshot_hash'] or row['do_not_contact'] or row['status']!='active':
                raise ValueError('确认过期或线索内容已变化，请重新审核。')
            # Recheck all known contact identities while holding the registration lock.
            for contact in contacts:
                matches,sources=find_matches(cur,p,dict(name_key=row['name_key'],email=contact['email'],website_host=row['website_host']))
                if matches is None or any(m['kind']!='business_lead' or m['id']!=row['id'] or m.get('blocked') for m in matches):
                    raise ValueError('转化发现重复或联系冲突，请先核对。')
            cur.execute('''INSERT INTO customers(customer_name,source,salesperson_userid,salesperson_name,sync_status)
                VALUES(%s,%s,%s,%s,'pending') RETURNING id''',(row['company_name'],'sales_lead:'+str(row['id']),p.salesperson_id,p.display_name))
            customer=cur.fetchone()['id']
            cur.execute("UPDATE customers SET db_customer_code=%s WHERE id=%s",(f'DBCUST-{customer:06d}',customer))
            mapping={}
            for contact in contacts:
                cur.execute('''INSERT INTO contacts(customer_id,contact_name,email,salesperson_userid,salesperson_name,sync_status)
                    VALUES(%s,%s,%s,%s,%s,'pending') RETURNING id''',
                    (customer,contact['contact_name'] or contact['email'],contact['email'],p.salesperson_id,p.display_name))
                cid=cur.fetchone()['id']
                cur.execute('UPDATE contacts SET db_contact_code=%s WHERE id=%s',(f'DBCONT-{cid:06d}',cid))
                mapping[str(contact['id'])]=cid
            cur.execute("UPDATE lead_conversions SET state='applied',customer_id=%s,contact_map=%s,confirmed_at=NOW() WHERE lead_id=%s",
                        (customer,Jsonb(mapping),row['id']))
            cur.execute("UPDATE leads SET status='converted',updated_at=NOW() WHERE id=%s",(row['id'],))
            audit(p.userid,'crm','lead_convert','success',secrets.token_hex(16),conn)
            return dict(customer_id=customer)
