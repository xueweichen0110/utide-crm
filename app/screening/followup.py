"""Lookup and confirmed updates for the AI lead workspace."""
from datetime import datetime, timedelta, timezone
import secrets
import hashlib

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.db import get_connection
from app.screening.ai_lead_sync import load_trace
from app.screening.intake import merge_sources, partition_contacts


def search(principal, q, limit):
    scope = principal.scope('ai_crm', 'read')
    q = q.strip()
    if not q:
        raise ValueError('请输入公司名称或筛选编号；未查询线索')
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT screening_id,company_name,source,contact_email,
                       next_action,next_followup_at FROM lead_screening_results
                       WHERE (%s::text IS NULL OR outreach_owner_userid=%s)
                         AND (position(lower(%s) in lower(company_name))>0 OR lower(screening_id)=lower(%s))
                       ORDER BY (lower(screening_id)=lower(%s)) DESC,id DESC LIMIT %s""",
                    (scope, scope, q, q, q, min(max(limit, 1), 50)))
        return {'type':'result','state':'ai_lead_search','items':cur.fetchall()}


def _lookup(cur, code, actor, *, lock=False):
    cur.execute("""SELECT id, outreach_owner_userid FROM lead_screening_results
                   WHERE screening_id=%s""" + (' FOR UPDATE' if lock else ''), (code,))
    row = cur.fetchone()
    if not row:
        raise ValueError('该筛选编号不存在；线索资料未修改')
    lead, trace = load_trace(cur, row['id'], lock=lock)
    if (row['outreach_owner_userid'] or trace['actor_userid']) != actor:
        raise ValueError('这条线索不在本人写入范围内；请联系负责人补充资料')
    return lead, trace


def _snapshot(lead, trace):
    from app.screening.intake_service import digest
    return digest({'source':lead['source'], 'next_action':lead['next_action'],
                   'next_followup_at':str(lead['next_followup_at']),
                   'company_email':lead['contact_email'],
                   'contacts':trace['payload'].get('contacts', [])})


def _merge_contacts(existing, incoming):
    public, people = partition_contacts(existing + incoming)
    # Preserve verification and row keys already used by the synchronization journal.
    by_key = {contact['contact_id']: contact for contact in public + people}
    for saved in existing:
        saved_public, saved_people = partition_contacts([saved])
        normalized = (saved_public or saved_people)[0]
        contact = by_key[normalized['contact_id']]
        for field in ('contact_id', 'verified'):
            if field in saved:
                contact[field] = saved[field]
    return public, people


def preview(principal, code, fields):
    from app.screening.intake_service import digest
    principal.require('ai_crm','write',principal.userid)
    if not code or not fields or set(fields) - {'source','contacts','next_action','next_followup_at'}:
        raise ValueError('请指定筛选编号及要补充的来源、联系人、下一步行动或跟进时间')
    for name, limit in [('source', 2000), ('next_action', 4000)]:
        if name in fields and (not isinstance(fields[name],str) or not fields[name].strip() or len(fields[name])>limit):
            raise ValueError(f'{name} 须为非空文本，最多 {limit} 字符；未生成预览')
    if 'next_followup_at' in fields:
        try:
            date = datetime.fromisoformat(fields['next_followup_at'])
            if date.utcoffset() is None:
                raise ValueError
        except (ValueError, TypeError):
            raise ValueError('跟进时间须提供日期、时间和时区；未生成预览') from None
    contacts=fields.get('contacts',[])
    if not isinstance(contacts,list) or len(contacts)>50 or any(
        not isinstance(c, dict) or set(c)-{'name','email','phone','title','kind'} or
        any(not isinstance(v,str) or len(v)>500 for v in c.values()) for c in contacts):
        raise ValueError('联系人资料格式不正确；未生成预览')
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        lead, trace = _lookup(cur,code,principal.userid)
        _merge_contacts(trace['payload'].get('contacts', []), contacts)
        plan = {'target_kind':'ai_lead','operation':'followup','screening_id':code,
                'before':_snapshot(lead,trace),'fields':fields}
        batch='MI-AI-'+secrets.token_hex(12)
        token='ri.'+secrets.token_hex(16)
        expires=datetime.now(timezone.utc)+timedelta(minutes=30)
        scope={'target_kind':'ai_lead','batch_code':batch,'plan_hash':digest(plan)}
        cur.execute("""INSERT INTO mail_import_batches(batch_code,actor_userid,file_sha256,filename,
                        row_count,mapping_hash,options_hash,plan_hash,plan)
                        VALUES(%s,%s,%s,'Agent补充',1,%s,%s,%s,%s)""",
                    (batch,principal.userid,digest(plan),digest('followup'),digest('ai_lead'),digest(plan),Jsonb(plan)))
        cur.execute("""INSERT INTO mail_prospect_previews(token_hash,actor_userid,operation,scope_hash,payload,expires_at)
                        VALUES(%s,%s,'import_roster',%s,%s,%s)""",
                    (hashlib.sha256(token.encode()).hexdigest(),principal.userid,digest(plan),Jsonb(scope),expires))
    return {'type':'result','state':'roster_preview','target_kind':'ai_lead','operation':'followup',
            'batch_code':batch,'confirmation_token':token,'scope_hash':digest(plan),'expires_at':expires.isoformat(),
            'preview':{'summary':{'objects_new':0,'contacts_total':len(contacts),'rows_total':1},
                       'screening_id':code,'company_name':lead['company_name'],'changes':fields}}


def apply_plan(cur, principal, plan):
    principal.require('ai_crm','write',principal.userid)
    code = plan['screening_id']
    lead, trace = _lookup(cur,code,principal.userid,lock=True)
    if _snapshot(lead,trace)!=plan['before']:
        raise ValueError('线索资料在预览后已变化；请重新预览，未覆盖现有资料')
    fields=plan['fields']
    if fields.get('contacts'):
        public, people = _merge_contacts(trace['payload'].get('contacts', []),fields['contacts'])
        cur.execute("""UPDATE mail_import_rows SET payload=jsonb_set(payload,'{contacts}',%s),updated_at=NOW()
                       WHERE id=%s""",(Jsonb(public+people),trace['import_row_id']))
        if public and not lead['contact_email'] and not lead['contact_name']:
            cur.execute('UPDATE lead_screening_results SET contact_email=%s WHERE id=%s',
                        (public[0]['email'],lead['id']))
    cur.execute("""UPDATE lead_screening_results SET source=%s,next_action=%s,next_followup_at=%s,updated_at=NOW()
                   WHERE id=%s""",
                (merge_sources(lead['source'],fields.get('source')),fields.get('next_action',lead['next_action']),
                 fields.get('next_followup_at',lead['next_followup_at']),lead['id']))
    return [{'id':lead['id'],'screening_id':code}]
