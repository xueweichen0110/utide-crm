"""Owner-scoped public company research. No mailbox or CRM service dependency."""
from concurrent.futures import ThreadPoolExecutor,as_completed
from contextlib import contextmanager
from collections import Counter
from datetime import datetime,timezone
import hashlib
import json
import threading
import time
import unicodedata
from urllib.parse import urlsplit
import uuid
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,model_validator
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.access_control import load_principal
from app.db import get_connection
from app.research_runner import JOB_POOL,COMPANY_WORKERS,run_company_research,review_company_research,read_company_research
from app.research_quality import Assessment

class CompanyTarget(BaseModel):
    model_config=ConfigDict(extra='forbid')
    company_name:str=Field(default='',max_length=255)
    website:str=Field(default='',max_length=2000)
    business_purpose:str=Field(default='',max_length=500)
    target_roles:list[str]=Field(default_factory=list,max_length=8)
    country:str=Field(default='',max_length=100)
    @model_validator(mode='after')
    def target(self):
        self.company_name=' '.join(unicodedata.normalize('NFKC',self.company_name).split())
        self.website=self.website.strip()
        self.business_purpose=' '.join(self.business_purpose.split())
        self.country=' '.join(self.country.split())
        self.target_roles=list(dict.fromkeys(' '.join(role.split()) for role in self.target_roles if role.strip()))
        if any(len(role)>120 for role in self.target_roles):raise ValueError('目标岗位过长')
        if self.website:
            parsed=urlsplit(self.website if '://' in self.website else 'https://'+self.website)
            if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError('官网地址无效')
            self.website=parsed.geturl()
            if not self.company_name:self.company_name=parsed.hostname
        if not self.company_name:raise ValueError('请提供公司名称或官网')
        return self

class ResearchStep(BaseModel):
    model_config=ConfigDict(extra='forbid')
    item_id:int=Field(ge=1)
    round:int=Field(ge=1,le=3)
    assessment:Assessment


class CompanyRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    action:Literal['company_start','company_status','company_step']
    companies:list[CompanyTarget]=Field(default_factory=list,max_length=100)
    job_id:uuid.UUID|None=None
    batch_id:uuid.UUID|None=None
    steps:list[ResearchStep]=Field(default_factory=list,max_length=5)
    offset:int=Field(default=0,ge=0)
    limit:int=Field(default=5,ge=1,le=5)
    wait_seconds:int=Field(default=0,ge=0,le=10)
    document_offset:int=Field(default=0,ge=0)
    document_limit:int=Field(default=4,ge=1,le=4)

def targets_key(target):
    return ('openclaw-quality-v1',target['company_name'].casefold(),target.get('website','').casefold().rstrip('/'),
        target.get('business_purpose','').casefold(),tuple(sorted(role.casefold() for role in target.get('target_roles',[]))),
        target.get('country','').casefold(),target.get('origin_batch_id',''))

class CompanyResearchStore:
    def start(self,actor,targets):
        key=hashlib.sha256(json.dumps(sorted(targets_key(item) for item in targets),ensure_ascii=False).encode()).hexdigest()
        rows=[dict(item,id=index,state='queued',evidence=None,error='') for index,item in enumerate(targets,1)]
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'utide:company-start:{actor}',))
            cur.execute("SELECT id FROM company_research_jobs WHERE actor_userid=%s AND request_key<>%s AND state IN ('queued','running')",(actor,key))
            active=cur.fetchone()
            if active:raise HTTPException(409,{'message':'已有本人的公司调查在进行，请先查询进度。','job_id':str(active['id'])})
            cur.execute('''INSERT INTO company_research_jobs(id,actor_userid,request_key,state,items)
                VALUES(%s,%s,%s,'queued',%s) ON CONFLICT(actor_userid,request_key) DO NOTHING RETURNING *''',
                (str(uuid.uuid4()),actor,key,Jsonb(rows)))
            row=cur.fetchone()
            if row:return dict(row),True
            cur.execute('SELECT * FROM company_research_jobs WHERE actor_userid=%s AND request_key=%s',(actor,key))
            return dict(cur.fetchone()),False
    def get(self,actor,job):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM company_research_jobs WHERE id=%s AND actor_userid=%s',(str(job),actor))
            row=cur.fetchone()
            if not row:raise HTTPException(404,'未找到本人的公司调查任务')
            return dict(row)
    def find_batch(self,actor,batch_id):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT * FROM company_research_jobs WHERE actor_userid=%s
                AND items @> %s ORDER BY updated_at DESC LIMIT 1''',
                (actor,Jsonb([{'origin_batch_id':str(batch_id)}])))
            row=cur.fetchone()
            return dict(row) if row else None
    @contextmanager
    def lock(self,actor,job):
        with get_connection() as conn:
            key=f'utide:company-research:{actor}:{job}'
            acquired=conn.execute('SELECT pg_try_advisory_lock(hashtextextended(%s,0))',(key,)).fetchone()[0]
            conn.commit()
            if not acquired:raise ValueError('该任务正在执行，请查看进度')
            try:yield
            finally:conn.execute('SELECT pg_advisory_unlock(hashtextextended(%s,0))',(key,))
    def set_state(self,actor,job,state):
        if state not in {'queued','running','completed','partial','failed'}:raise ValueError('非法状态')
        with get_connection() as conn:
            result=conn.execute('''UPDATE company_research_jobs SET state=%s,updated_at=NOW(),
                completed_at=CASE WHEN %s IN ('completed','partial','failed') THEN NOW() ELSE NULL END
                WHERE id=%s AND actor_userid=%s''',(state,state,str(job),actor))
            if result.rowcount!=1:raise ValueError('任务不存在')
    def set_item(self,actor,job,index,values):
        if not set(values)<= {'state','evidence','error','metrics'}:raise ValueError('非法公司更新')
        with get_connection() as conn:
            result=conn.execute('''UPDATE company_research_jobs SET items=jsonb_set(items,%s,
                (items->%s)||%s),updated_at=NOW() WHERE id=%s AND actor_userid=%s
                AND %s>=0 AND jsonb_array_length(items)>%s''',
                ([str(index-1)],index-1,Jsonb(values),str(job),actor,index-1,index-1))
            if result.rowcount!=1:raise ValueError('调查目标不存在')

_scheduled=set()
_rerun=set()
_gate=threading.Lock()

def schedule_job(actor,job,store):
    key=(actor,str(job))
    with _gate:
        if key in _scheduled:
            _rerun.add(key)
            return
        _scheduled.add(key)
    def work():
        try:run_job(actor,job,store)
        finally:
            with _gate:
                _scheduled.discard(key)
                again=key in _rerun
                _rerun.discard(key)
            if again:schedule_job(actor,job,store)
    try:JOB_POOL.submit(work)
    except Exception:
        with _gate:
            _scheduled.discard(key);_rerun.discard(key)
        raise

def run_job(actor,job,store,principal_loader=load_principal):
    try:
        with store.lock(actor,job):
            current=store.get(actor,job)
            if current['state'] not in ('queued','running'):return
            store.set_state(actor,job,'running')
            def investigate(item):
                try:
                    principal=principal_loader(actor)
                    if not principal or principal.userid!=actor:raise PermissionError('identity_changed')
                    store.set_item(actor,job,item['id'],{'state':'running','error':''})
                    result=run_company_research(actor,job,{'id':item['id'],'input':item},task_kind='company')
                    state='awaiting_review' if result.get('awaiting_review') else ('completed' if result.get('success') else ('not_found' if result.get('error') in ('no_exact_company_match','company_identity_unresolved') else 'failed'))
                    evidence=dict(result.get('evidence') or {},research={key:result.get(key) for key in ('stop_reason','rounds','searches','fetches')})
                    store.set_item(actor,job,item['id'],{'state':state,'evidence':evidence,
                        'metrics':result.get('metrics',{}),'error':result.get('error','')})
                except Exception:
                    store.set_item(actor,job,item['id'],{'state':'failed','error':'身份或调查服务异常，未确认结果'})
            pending=[item for item in current['items'] if item['state'] in ('queued','running')]
            with ThreadPoolExecutor(max_workers=COMPANY_WORKERS,thread_name_prefix='company-research') as pool:
                for future in as_completed([pool.submit(investigate,item) for item in pending]):future.result()
            states=[item['state'] for item in store.get(actor,job)['items']]
            state=job_state(states)
            store.set_state(actor,job,state)
    except Exception:
        # A lock held by another worker must not change its job to failed.
        return


def job_state(states):
    if any(value in ('queued','running','awaiting_review') for value in states):return 'running'
    return 'failed' if states and all(value=='failed' for value in states) else ('partial' if 'failed' in states else 'completed')

def handle_company_research(principal,request,*,store=None,schedule=None,batch_service=None):
    data=CompanyRequest.model_validate(request)
    if not getattr(principal,'userid',None):raise HTTPException(403,'缺少可信身份')
    store=store or CompanyResearchStore()
    if data.action=='company_start':
        if set(request)-{'action','companies','batch_id'} or bool(data.companies)==bool(data.batch_id):raise ValueError('请提供公司目标或本人名单批次之一')
        if data.batch_id:
            from app.mail.batch import BatchService
            service=batch_service or BatchService()
            address=service.authorize(principal,False)
            batch=service.store.get(principal.userid,address,str(data.batch_id))
            data.companies=[CompanyTarget(**{key:item['input'].get(key,[] if key=='target_roles' else '') for key in
                ('company_name','website','business_purpose','target_roles','country')}) for item in batch['items'] if item['input'].get('company_name')]
            if not data.companies:raise ValueError('本人名单没有可调查公司')
        targets=[];seen=set()
        for target in data.companies:
            item=target.model_dump()
            if data.batch_id:item['origin_batch_id']=str(data.batch_id)
            key=targets_key(item)
            if key not in seen:seen.add(key);targets.append(item)
        job,created=store.start(principal.userid,targets)
        if job['state'] in ('queued','running'):(schedule or schedule_job)(principal.userid,str(job['id']),store)
        return {'type':'result','job_id':str(job['id']),'state':job['state'],'reused':not created,
            'company_count':len(job['items']),'message':'已提交公司调查；请用company_status查看后台进度和结果，无需指定浏览器。'}
    if data.action=='company_step':
        if set(request)-{'action','job_id','steps'} or not data.job_id or not data.steps:raise ValueError('缺少公司调查轮次')
        if len({step.item_id for step in data.steps})!=len(data.steps):raise ValueError('同一公司不能在一轮重复提交')
        with store.lock(principal.userid,str(data.job_id)):
            job=store.get(principal.userid,str(data.job_id))
            by_id={item['id']:item for item in job['items']}
            if any(step.item_id not in by_id for step in data.steps):raise ValueError('公司不属于本人任务')
            errors=[]
            for step in data.steps:
                item=by_id[step.item_id]
                try:
                    result=review_company_research(principal.userid,str(data.job_id),{'id':item['id'],'input':item},step.round,step.assessment.model_dump())
                except ValueError:
                    errors.append({'item_id':step.item_id,'message':'核对轮次或证据已变化，请读取最新company_status后重提该公司。'})
                    continue
                state='queued' if result.get('queued') else ('awaiting_review' if result.get('awaiting_review') else ('completed' if result.get('success') else 'not_found'))
                store.set_item(principal.userid,str(data.job_id),step.item_id,{'state':state,'evidence':result.get('evidence'),
                    'error':result.get('error','')})
            latest=store.get(principal.userid,str(data.job_id))
            store.set_state(principal.userid,str(data.job_id),job_state([item['state'] for item in latest['items']]))
        if any(item['state']=='queued' for item in latest['items']):
            (schedule or schedule_job)(principal.userid,str(data.job_id),store)
        return {'type':'result','job_id':str(data.job_id),'state':job_state([item['state'] for item in latest['items']]),
            'errors':errors,
            'message':'本轮核对已保存；有补查时复用同一队列并行执行，请读取company_status。'}
    if set(request)-{'action','job_id','offset','limit','wait_seconds','document_offset','document_limit'} or not data.job_id:raise ValueError('请指定本人任务')
    job=store.get(principal.userid,str(data.job_id))
    deadline=time.monotonic()+data.wait_seconds
    while data.wait_seconds and any(item['state'] in ('queued','running') for item in job['items']) and time.monotonic()<deadline:
        time.sleep(min(.5,max(0,deadline-time.monotonic())))
        job=store.get(principal.userid,str(data.job_id))
    rows=job['items'][data.offset:data.offset+data.limit]
    for row in rows:
        if row['state']=='awaiting_review':
            result=read_company_research(principal.userid,str(data.job_id),row,data.document_offset,data.document_limit)
            if result:row['evidence']=result['evidence']
    created=job.get('created_at');finished=job.get('completed_at') or datetime.now(timezone.utc)
    elapsed=max(0,round((finished-created).total_seconds()*1000)) if created else 0
    return {'type':'result','job_id':str(job['id']),'state':job['state'],'items':rows,
        'counts':dict(Counter(item['state'] for item in job['items'])),'elapsed_ms':elapsed,
        'company_count':len(job['items']),'next_offset':data.offset+len(rows) if data.offset+len(rows)<len(job['items']) else None,
        'message':'公开公司调查结果；只报告有来源的事实和缺失项，不代表已完成监管核查。'}
