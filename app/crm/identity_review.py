"""Bounded identity review; recording a decision never writes CRM business objects."""
import hashlib
import json
import secrets
from uuid import UUID
from datetime import datetime,timedelta,timezone
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel,ConfigDict,Field
from typing import Literal
from app.db import get_connection
from app.leads.service import name_key
from app.leads.store import duplicate_notice


class IdentityReviewError(ValueError):
    """Safe business reason; never include submitted values or database errors."""


def token_digest(token):return hashlib.sha256(token.encode()).hexdigest()


def review_payload(row):
    return {key:row[key] for key in ('source_batch','source_row','payload','candidates','decisions','state')}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str,separators=(',',':')).encode()).hexdigest()


def candidate_version(row):
    return fingerprint({**{key:row.get(key) for key in ('kind','id','name','owner','owner_name','country_region')},'emails':sorted(row.get('emails') or [])})


def candidate_summary(p,row,ref):
    result={'candidate_ref':ref,'company_name':row['name'],'kind':row['kind'],**duplicate_notice(row)}
    if 'score' in row:result['similarity_score']=row['score']
    try:p.require('crm','read',row.get('owner'))
    except HTTPException:result['can_view_details']=False
    else:
        result.update(can_view_details=True,id=row['id'],country_region=row.get('country_region') or '',emails=row.get('emails') or [])
    return result


def validate_decisions(company,candidates,decisions):
    refs=[item['candidate_ref'] for item in decisions]
    if len(refs)!=len(set(refs)) or set(refs)!=set(candidates):
        raise IdentityReviewError('请逐一处理本行全部候选，不可遗漏或添加其他候选')
    for item in decisions:
        if item['outcome'] not in ('same','different','skip') or not item.get('reason','').strip():
            raise IdentityReviewError('请提供核实结论和依据')
        candidate=candidates[item['candidate_ref']]
        if item['outcome']=='different' and name_key(candidate['name'])==name_key(company):
            raise IdentityReviewError('同名主体需管理员进一步核实，不能直接排除精确重复')
    return decisions


def lookup_candidates(cur,payload):
    company=payload.get('customer',{}).get('customer_name')
    if not company:raise IdentityReviewError('主体核实只适用于新增客户资料')
    key=name_key(company)
    cur.execute('SET LOCAL pg_trgm.similarity_threshold = 0.3')
    # Existing schemas only; identity evidence is not added to customer field contracts.
    cur.execute("""SELECT kind,id,name,owner,owner_name,country_region,emails,score FROM (
      SELECT 'customer' AS kind,c.id,c.customer_name AS name,c.salesperson_userid AS owner,
       COALESCE(NULLIF(BTRIM(c.salesperson_name),''),(SELECT u.display_name FROM agent_users u
         WHERE u.crm_salesperson_userid=c.salesperson_userid ORDER BY u.wecom_userid LIMIT 1),'') AS owner_name,
       c.country_region,COALESCE((SELECT jsonb_agg(DISTINCT LOWER(t.email)) FROM contacts t
          WHERE t.customer_id=c.id AND NULLIF(t.email,'') IS NOT NULL),'[]'::jsonb) AS emails,
       similarity(LOWER(c.customer_name),%s) AS score
      FROM customers c WHERE LOWER(c.customer_name) %% %s
      UNION ALL
      SELECT 'business_lead',l.id,l.company_name,l.salesperson_userid,
       COALESCE((SELECT u.display_name FROM agent_users u WHERE u.crm_salesperson_userid=l.salesperson_userid
         ORDER BY u.wecom_userid LIMIT 1),''),NULL,
       COALESCE((SELECT jsonb_agg(DISTINCT LOWER(t.email)) FROM lead_contacts t
         WHERE t.lead_id=l.id AND NULLIF(t.email,'') IS NOT NULL),'[]'::jsonb),similarity(l.name_key,%s)
      FROM leads l WHERE l.name_key %% %s AND l.status<>'converted'
      ) matches ORDER BY score DESC,kind,id LIMIT 21""",(key,)*4)
    rows=[dict(row) for row in cur.fetchall()]
    if len(rows)>20:raise IdentityReviewError('相近候选超过20条，请补充公司资料缩小范围后核实')
    return rows


class IdentityDecision(BaseModel):
    model_config=ConfigDict(extra='forbid')
    candidate_ref:str=Field(min_length=1,max_length=100)
    outcome:Literal['same','different','skip']
    reason:str=Field(min_length=1,max_length=1000)


class IdentityReviewAction(BaseModel):
    model_config=ConfigDict(extra='forbid')
    action:Literal['inspect','propose']
    batch_id:UUID | None=None
    row:int | None=Field(default=None,ge=1,le=50)
    review_token:str | None=Field(default=None,max_length=200)
    decisions:list[IdentityDecision]=Field(default_factory=list,max_length=20)


class IdentityReviewService:
    def __init__(self,connect=get_connection,batches=None):
        self.connect=connect
        if batches is None:
            from app.crm.batch import BatchStore
            batches=BatchStore()
        self.batches=batches

    @staticmethod
    def load(cur,p,token):
        from app.crm.operations import authorize
        authorize(p)
        if not isinstance(token,str) or not token.startswith('ir.'):raise IdentityReviewError('请使用本次主体核实凭据')
        cur.execute('SELECT *,snapshot_hash AS scope_hash FROM crm_operation_previews WHERE token_hash=%s AND actor_userid=%s FOR UPDATE',(token_digest(token),p.userid))
        row=cur.fetchone()
        if not row:raise HTTPException(404,'未找到本人主体核实记录')
        if row['salesperson_userid']!=p.salesperson_id:raise IdentityReviewError('销售映射已变化，请重新核实')
        if row['expires_at']<=datetime.now(timezone.utc):raise IdentityReviewError('主体核实已过期，请重新查询候选')
        metadata=row['payload']
        if metadata.get('kind')!='identity_review':raise IdentityReviewError('核实凭据类型不匹配')
        return {**row,**{key:metadata[key] for key in ('source_batch','source_row','payload','candidates','decisions','state')}}

    def inspect(self,p,batch_id,row_number):
        from app.crm.operations import authorize
        authorize(p)
        batch=self.batches.load(p,batch_id)
        if batch['state']=='cancelled':raise IdentityReviewError('批次已取消，请重新预览')
        selected=[item for item in batch['items'] if item['row']==row_number]
        if len(selected)!=1:raise IdentityReviewError('未找到本批次对应行')
        item=selected[0]
        if (item.get('result') or {}).get('status')=='pg_saved':raise IdentityReviewError('本行已经保存，请查看原结果，不重复新建')
        payload={key:value for key,value in item['preview'].items() if key in ('customer','contact','activity','opportunity','customer_id')}
        token='ir.'+secrets.token_urlsafe(32)
        with self.connect() as conn,conn.cursor(row_factory=dict_row) as cur:
            candidates={secrets.token_urlsafe(18):row for row in lookup_candidates(cur,payload)}
            if not candidates:raise IdentityReviewError('当前未找到相近候选，请重新生成录入预览')
            scope=fingerprint({'payload':payload,'candidates':candidates})
            metadata=dict(kind='identity_review',source_batch=batch_id,source_row=row_number,payload=payload,
                          candidates=candidates,decisions=[],state='inspected')
            cur.execute("""INSERT INTO crm_operation_previews(token_hash,actor_userid,salesperson_userid,
              payload,snapshot_hash,expires_at) VALUES(%s,%s,%s,%s,%s,%s)""",
              (token_digest(token),p.userid,p.salesperson_id,Jsonb(metadata),scope,datetime.now(timezone.utc)+timedelta(minutes=10)))
        return {'review_token':token,'source_row':row_number,'customer':payload.get('customer'),
                'candidates':[candidate_summary(p,row,ref) for ref,row in candidates.items()],
                'message':'请查询候选并逐一说明同一家、不同公司或暂时跳过及依据；本次未写客户或联系人。'}

    def propose(self,p,token,decisions):
        with self.connect() as conn,conn.cursor(row_factory=dict_row) as cur:
            row=self.load(cur,p,token)
            if row['state']=='confirmed':raise IdentityReviewError('本次核实已经确认，请使用原核实结果重新预览')
            validate_decisions(row['payload']['customer']['customer_name'],row['candidates'],decisions)
            scope=fingerprint({'payload':row['payload'],'candidates':row['candidates'],'decisions':decisions})
            row.update(decisions=decisions,state='proposed')
            metadata=dict(kind='identity_review',**review_payload(row))
            cur.execute("UPDATE crm_operation_previews SET payload=%s,snapshot_hash=%s WHERE token_hash=%s",
                (Jsonb(metadata),scope,token_digest(token)))
        outcomes={item['outcome'] for item in decisions}
        return {'review_token':token,'scope_hash':scope,'source_row':row['source_row'],
                'company_name':row['payload']['customer']['customer_name'],
                'decisions':[{**decision,'candidate':candidate_summary(p,row['candidates'][decision['candidate_ref']],decision['candidate_ref'])} for decision in decisions],
                'items':[{**row['payload'],'identity_review_token':token,'identity_review_version':scope}] if outcomes=={'different'} else [],
                'message':'核实建议已保存，未写客户或联系人。不同主体结论必须展示在新的录入预览中，由用户确认实际录入范围；同一家或跳过的行不新建。'}



def ensure_candidates_unchanged(review,current):
    before={(row['kind'],row['id']):candidate_version(row) for row in review['candidates'].values()}
    after={(row['kind'],row['id']):candidate_version(row) for row in current}
    if before!=after:raise IdentityReviewError('候选资料或负责人已变化，或出现新候选，请重新核实')


def reviewed_exclusions(cur,p,payload,token,batch_customer_ids=()):
    """Internal proof lookup; no arbitrary model-provided exclusion IDs."""
    with cur.connection.cursor(row_factory=dict_row) as reader:
        row=IdentityReviewService.load(reader,p,token)
        if row['state'] not in ('proposed','confirmed') or {item['outcome'] for item in row['decisions']}!={'different'}:
            raise IdentityReviewError('本行尚未提出完整的不同主体结论')
        if fingerprint(row['payload'])!=fingerprint(payload):raise IdentityReviewError('录入资料已变化，请重新核实主体')
        current=[candidate for candidate in lookup_candidates(reader,payload)
                 if not (candidate['kind']=='customer' and candidate['id'] in batch_customer_ids)]
        ensure_candidates_unchanged(row,current)
        return {**{kind:[candidate['id'] for candidate in row['candidates'].values() if candidate['kind']==kind]
                for kind in ('customer','business_lead')},'scope_hash':row['scope_hash'],
                'notes':[f'与“{row["candidates"][decision["candidate_ref"]]["name"]}”按本次核实建议视为不同公司；依据：{decision["reason"]}' for decision in row['decisions']]}
