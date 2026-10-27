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


def registration_lock(cur):
    # ponytail: one short registration lock; shard only after measured contention.
    cur.execute("SELECT pg_advisory_xact_lock(hashtext('utide:crm-registration'))")


def decide(p,data,matches):
    targets=set()
    for m in matches:
        if m.get('blocked') or m.get('owner')!=p.salesperson_id or name_key(m['name'])!=data['name_key']:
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


def find_matches(cur,p,data):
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
        OR LOWER(BTRIM(contact_email))=%s LIMIT 51''',(like,email))
    sources=[]
    for row in cur.fetchall():
        if row['do_not_contact']: return None,[]
        if any(m.get('screening_id')==row['id'] for m in matches): continue
        allowed=(row['outreach_owner_userid']==p.userid and not row['do_not_contact']
                 and name_key(row['company_name'])==key and (row['contact_email'] or '').strip().lower()==email
                 and (('ai_crm','read_own') in p.permissions or p.all('ai_crm','read')))
        if not allowed: return None,[]
        sources.append(row['id'])
    cur.execute('''SELECT id,crm_customer_id FROM customer_candidates WHERE
        LOWER(REGEXP_REPLACE(BTRIM(customer_name),'\\s+',' ','g')) LIKE %s LIMIT 51''',(like,))
    for row in cur.fetchall():
        if any(m.get('candidate_id')==row['id'] or (row['crm_customer_id'] and m['kind']=='customer' and m['id']==row['crm_customer_id']) for m in matches):
            continue
        # Candidates have no trustworthy sales owner: require explicit reconciliation.
        return None,[]
    if len(matches)>50 or len(sources)>1: return None,[]
    # Only minimal conflict evidence, never another mailbox's subject or body.
    cur.execute('''SELECT DISTINCT actor_userid,lead_id,customer_id,business_lead_id
        FROM customer_email_interactions WHERE LOWER(BTRIM(sender_email))=%s
        OR EXISTS(SELECT 1 FROM unnest(recipient_emails) AS a WHERE LOWER(BTRIM(a))=%s) LIMIT 51''',(email,email))
    history=cur.fetchall()
    identities={(m['kind'],m['id']) for m in matches}
    identities.update(('lead',i) for i in sources)
    for row in history:
        kind,target=message_identity(row)
        if kind:
            kind,target=canonical(cur,kind,target)
        if row['actor_userid']!=p.userid or not kind or (kind,target) not in identities:
            return None,[]
    if len(history)>50: return None,[]
    return matches,sources


def message_identity(row):
    for field,kind in (('business_lead_id','business_lead'),('lead_id','lead'),('customer_id','customer')):
        if row.get(field): return kind,row[field]
    return None,None


def guard_customer_intake(cur,p,company,email=''):
    registration_lock(cur)
    data=dict(name_key=name_key(company),email=(email or '').strip().lower())
    with cur.connection.cursor(row_factory=dict_row) as reader:
        matches,sources=find_matches(reader,p,data)
    outcome=decide(p,data,matches) if matches is not None else dict(stage='needs_review')
    # Existing intake explicitly addresses a uniquely owned customer by name.
    if (not email and matches and all(m['kind']=='customer' and m.get('owner')==p.salesperson_id
            and name_key(m['name'])==data['name_key'] and not m.get('blocked') for m in matches)
            and len({m['id'] for m in matches})==1):
        outcome=dict(stage='customer_ready',target_id=matches[0]['id'])
    if sources or outcome['stage'] not in ('new','customer_ready'):
        raise ValueError('存在需核对的线索或联系记录，请先完成线索转客户。')
    return outcome.get('target_id')


class LeadStore:
    def search(self,p,q):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT id,company_name,status,do_not_contact FROM leads
                WHERE salesperson_userid=%s AND status<>'converted' AND company_name ILIKE %s
                ORDER BY id DESC LIMIT 20''',(p.salesperson_id,'%'+q+'%'))
            return [dict(r) for r in cur.fetchall()]

    def ensure(self,p,data):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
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
