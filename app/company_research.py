"""Owner-scoped public company research. No mailbox or CRM service dependency."""
from concurrent.futures import ThreadPoolExecutor,as_completed
from contextlib import contextmanager
from collections import Counter
from datetime import datetime,timezone
import hashlib
import json
import threading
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
from app.research_runner import JOB_POOL,COMPANY_WORKERS,run_company_research

class CompanyTarget(BaseModel):
    model_config=ConfigDict(extra='forbid')
    company_name:str=Field(default='',max_length=255)
    website:str=Field(default='',max_length=2000)
    @model_validator(mode='after')
    def target(self):
        self.company_name=' '.join(unicodedata.normalize('NFKC',self.company_name).split())
        self.website=self.website.strip()
        if self.website:
            parsed=urlsplit(self.website if '://' in self.website else 'https://'+self.website)
            if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError('官网地址无效')
            self.website=parsed.geturl()
            if not self.company_name:self.company_name=parsed.hostname
        if not self.company_name:raise ValueError('请提供公司名称或官网')
        return self

class CompanyRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    action:Literal['company_start','company_status']
    companies:list[CompanyTarget]=Field(default_factory=list,max_length=100)
    job_id:uuid.UUID|None=None
    offset:int=Field(default=0,ge=0)
    limit:int=Field(default=5,ge=1,le=5)

def targets_key(target):
    return (target['company_name'].casefold(),target.get('website','').casefold().rstrip('/'))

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
_gate=threading.Lock()

def schedule_job(actor,job,store):
    key=(actor,str(job))
    with _gate:
        if key in _scheduled:return
        _scheduled.add(key)
    def work():
        try:run_job(actor,job,store)
        finally:
            with _gate:_scheduled.discard(key)
    try:JOB_POOL.submit(work)
    except Exception:
        with _gate:_scheduled.discard(key)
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
                    state='completed' if result.get('success') else ('not_found' if result.get('error')=='no_exact_company_match' else 'failed')
                    store.set_item(actor,job,item['id'],{'state':state,'evidence':result.get('evidence'),
                        'metrics':result.get('metrics',{}),'error':result.get('error','')})
                except Exception:
                    store.set_item(actor,job,item['id'],{'state':'failed','error':'身份或调查服务异常，未确认结果'})
            pending=[item for item in current['items'] if item['state'] in ('queued','running')]
            with ThreadPoolExecutor(max_workers=COMPANY_WORKERS,thread_name_prefix='company-research') as pool:
                for future in as_completed([pool.submit(investigate,item) for item in pending]):future.result()
            states=[item['state'] for item in store.get(actor,job)['items']]
            state='failed' if all(value=='failed' for value in states) else ('partial' if 'failed' in states else 'completed')
            store.set_state(actor,job,state)
    except Exception:
        # A lock held by another worker must not change its job to failed.
        return

def handle_company_research(principal,request,*,store=None,schedule=None):
    data=CompanyRequest.model_validate(request)
    if not getattr(principal,'userid',None):raise HTTPException(403,'缺少可信身份')
    store=store or CompanyResearchStore()
    if data.action=='company_start':
        if set(request)-{'action','companies'} or not data.companies:raise ValueError('请提供明确的公司目标')
        targets=[];seen=set()
        for target in data.companies:
            item=target.model_dump();key=targets_key(item)
            if key not in seen:seen.add(key);targets.append(item)
        job,created=store.start(principal.userid,targets)
        if job['state'] in ('queued','running'):(schedule or schedule_job)(principal.userid,str(job['id']),store)
        return {'type':'result','job_id':str(job['id']),'state':job['state'],'reused':not created,
            'company_count':len(job['items']),'message':'已提交公司调查；请用company_status查看后台进度和结果，无需指定浏览器。'}
    if set(request)-{'action','job_id','offset','limit'} or not data.job_id:raise ValueError('请指定本人任务')
    job=store.get(principal.userid,str(data.job_id));rows=job['items'][data.offset:data.offset+data.limit]
    created=job.get('created_at');finished=job.get('completed_at') or datetime.now(timezone.utc)
    elapsed=max(0,round((finished-created).total_seconds()*1000)) if created else 0
    return {'type':'result','job_id':str(job['id']),'state':job['state'],'items':rows,
        'counts':dict(Counter(item['state'] for item in job['items'])),'elapsed_ms':elapsed,
        'company_count':len(job['items']),'next_offset':data.offset+len(rows) if data.offset+len(rows)<len(job['items']) else None,
        'message':'公开公司调查结果；只报告有来源的事实和缺失项，不代表已完成监管核查。'}
