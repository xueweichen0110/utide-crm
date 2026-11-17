"""Authorized batch research; reuse the bounded Node IQS/evidence implementation."""
import json
import hashlib
import logging
import os
from pathlib import Path
import subprocess
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor,as_completed
from typing import Literal
import uuid
from pydantic import BaseModel, ConfigDict, Field
from app.mail.research_store import ResearchStore
from app.research_runner import JOB_POOL,COMPANY_WORKERS,run_company_research,cache_paths

ROOT=Path(__file__).resolve().parents[2]
LOGGER=logging.getLogger('utide.mail.research')
LOGGER.setLevel(logging.INFO)
if not LOGGER.handlers:LOGGER.addHandler(logging.StreamHandler())
LOGGER.propagate=False


class ResearchAction(BaseModel):
    model_config=ConfigDict(extra='forbid')
    action: Literal['search','fetch','summary','batch_start','batch_status']
    batch_id: uuid.UUID
    item_id: int|None=Field(default=None,ge=1)
    query: str=Field(default='',max_length=1000)
    url: str=Field(default='',max_length=2000)
    offset: int=Field(default=0,ge=0)
    limit: int=Field(default=5,ge=1,le=5)


_scheduled=set()
_scheduled_lock=threading.Lock()


def run_scoped_research(actor,batch_id,item,operation,query='',url=''):
    if operation=='summary':
        evidence=unified_batch_evidence(actor,batch_id,item)
        if evidence is not None:return {'success':True,'evidence':evidence}
        checkpoint=cache_paths(ROOT/'.private',actor,batch_id,item['id'],item['input']['company_name'],'batch')[-1]
        if checkpoint.exists():
            state=json.loads(checkpoint.read_text(encoding='utf-8'))
            result=state.get('result',{})
            return {'success':True,'evidence':result.get('evidence',state.get('evidence',{}))}
    started=time.monotonic()
    scope={'actor':actor,'task':f'batch:{batch_id}',
           'company':f'{item["id"]}:{item["input"]["company_name"]}'}
    data={'scope':scope,'operation':operation,'query':query,'url':url,
          'company_name':item['input']['company_name'],'website':item['input'].get('website',''),
          'directory':str(ROOT/'.private'/'mail_research')}
    try:
        result=subprocess.run([os.getenv('NODE_EXECUTABLE','node'),str(ROOT/'modules/iqs_search/runner.mjs')],
            input=json.dumps(data),capture_output=True,text=True,timeout=28,cwd=ROOT,check=False)
        if len(result.stdout)>60000: raise ValueError('large_output')
        value=json.loads(result.stdout)
        if not isinstance(value,dict):raise ValueError('invalid_output')
    except (OSError,ValueError,subprocess.TimeoutExpired):
        value={'success':False,'error':'research_unavailable_do_not_repeat'}
    metrics={'elapsed_ms':round((time.monotonic()-started)*1000),
             'result_chars':len(json.dumps(value,ensure_ascii=False)),
             'reused':bool(value.get('reused'))}
    value['metrics']=metrics
    # No query, page body, mailbox address, credentials or raw actor in operational logs.
    LOGGER.info('mail_research_metrics %s',json.dumps(dict(metrics,
        actor_tag=hashlib.sha256(actor.encode()).hexdigest()[:16],batch_id=str(batch_id),
        item_id=item['id'],operation=operation,success=bool(value.get('success')))))
    return value


def _run_node(data,timeout):
    try:
        result=subprocess.run([os.getenv('NODE_EXECUTABLE','node'),str(ROOT/'modules/iqs_search/runner.mjs')],
            input=json.dumps(data),capture_output=True,text=True,timeout=timeout,cwd=ROOT,check=False)
        if len(result.stdout)>60000:raise ValueError('large_output')
        value=json.loads(result.stdout)
        if not isinstance(value,dict):raise ValueError('invalid_output')
        return value
    except (OSError,ValueError,subprocess.TimeoutExpired):
        return {'success':False,'error':'research_unavailable_do_not_repeat'}


def run_scoped_batch_research(actor,batch_id,item):
    value=run_company_research(actor,batch_id,item,task_kind='batch')
    metrics=value['metrics']
    LOGGER.info('mail_research_batch_metrics %s',json.dumps(dict(metrics,
        actor_tag=hashlib.sha256(actor.encode()).hexdigest()[:16],batch_id=str(batch_id),item_id=item['id'],
        success=bool(value.get('success')))))
    return value


def _schedule(job_id,actor,address,batch_id,batch_service,research_store):
    with _scheduled_lock:
        if job_id in _scheduled:return
        _scheduled.add(job_id)
    def run():
        try:_run_batch(actor,address,batch_id,batch_service,research_store)
        finally:
            with _scheduled_lock:_scheduled.discard(job_id)
    JOB_POOL.submit(run)


def _company_key(row):
    name=unicodedata.normalize('NFKC',str(row.get('company_name') or '')).casefold()
    name=''.join(ch for ch in name if ch.isalnum())
    website=str(row.get('website') or '').strip().lower().removeprefix('https://').removeprefix('http://').split('/')[0].removeprefix('www.')
    context=json.dumps([row.get('business_purpose',''),row.get('target_roles',[]),row.get('country','')],ensure_ascii=False,sort_keys=True)
    return name+'|'+website+'|'+context


def _run_batch(actor,address,batch_id,batch_service,research_store):
    try:
        with research_store.lock(actor,address,batch_id):
            job=research_store.get(actor,address,batch_id)
            if job['state'] in ('completed','partial','failed'):return
            # A process restart releases the advisory lock; unfinished rows are safe to resume
            # because the IQS budget ledger is persistent and marks interrupted calls consumed.
            groups={}
            for row in job['items']:
                if row['state'] in ('queued','running'):
                    research_store.set_item(actor,address,batch_id,row['id'],'queued',error='')
                    groups.setdefault(_company_key(row),[]).append(row)
            research_store.set_job(actor,address,batch_id,'running')
            representatives=[rows[0] for rows in groups.values() if rows[0].get('company_name')]
            def investigate(row):
                linked_rows=groups[_company_key(row)]
                try:
                    p=batch_service.pilot.principal_loader(actor)
                    if not p or p.userid!=actor or batch_service.authorize(p,False)!=address:
                        raise PermissionError('mailbox_access_changed')
                    for linked in linked_rows:
                        research_store.set_item(actor,address,batch_id,linked['id'],'running',error='')
                    original={'id':row['id'],'input':{key:row.get(key,[] if key=='target_roles' else '') or ([] if key=='target_roles' else '')
                        for key in ('company_name','website','business_purpose','target_roles','country')}}
                    result=run_scoped_batch_research(actor,batch_id,original)
                    state='completed' if result.get('success') else ('not_found' if result.get('error') in ('no_exact_company_match','company_identity_unresolved') else 'failed')
                    error='' if state=='completed' else ('未找到可确认的公司匹配；请核对名称或补充官网。' if state=='not_found' else '调查未完成，请查看运行状态后再处理。')
                    for linked in linked_rows:
                        research_store.set_item(actor,address,batch_id,linked['id'],state,evidence=result,error=error)
                    return state
                except Exception:
                    for linked in linked_rows:
                        try:research_store.set_item(actor,address,batch_id,linked['id'],'failed',error='权限或检索服务异常；未确认公司结果。')
                        except Exception:pass
                    return 'failed'
            failures=0
            if representatives:
                with ThreadPoolExecutor(max_workers=COMPANY_WORKERS,thread_name_prefix='mail-research-company') as pool:
                    futures=[pool.submit(investigate,row) for row in representatives]
                    for future in as_completed(futures):
                        try:
                            if future.result()=='failed':failures+=1
                        except Exception:
                            failures+=1
            latest=research_store.get(actor,address,batch_id)
            states=[row['state'] for row in latest['items']]
            terminal={'completed','not_found','skipped','failed'}
            if not states or all(state in terminal for state in states):
                state='completed' if failures==0 else ('partial' if any(x in ('completed','not_found') for x in states) else 'failed')
                research_store.set_job(actor,address,batch_id,state)
            else:research_store.set_job(actor,address,batch_id,'partial')
    except Exception:
        # Keep rows' durable states for explicit resumption; do not expose exception details.
        try:research_store.set_job(actor,address,batch_id,'failed')
        except Exception:pass


def _batch_status(job,offset,limit):
    counts={}
    for item in job['items']:counts[item['state']]=counts.get(item['state'],0)+1
    rows=job['items'][offset:offset+limit]
    messages={'queued':'排队中','running':'调查中','completed':'已完成','partial':'部分完成','failed':'失败',
        'not_found':'未找到匹配','skipped':'已跳过'}
    output=[]
    for row in rows:
        output.append({k:row[k] for k in ('id','row_number','company_name','state','evidence','error')})
    return dict(type='result',job_id=str(job['id']),batch_id=str(job['batch_id']),state=job['state'],counts=counts,
        items=output,next_offset=offset+len(rows) if offset+len(rows)<len(job['items']) else None,
        message=f'名单调查{messages.get(job["state"],job["state"])}，共{len(job["items"])}行；本页{len(rows)}行。')


def handle_research(principal,request,service=None,research_store=None,schedule=None):
    from app.mail.batch import BatchService
    data=ResearchAction.model_validate(request)
    if data.action in ('search','fetch','summary') and data.item_id is None:raise ValueError('缺少真实名单行编号。')
    if data.action=='search' and (not data.query.strip() or data.url):raise ValueError('搜索字段不匹配。')
    if data.action=='fetch' and (not data.url.strip() or data.query):raise ValueError('抓取字段不匹配。')
    if data.action=='summary' and (data.query or data.url):raise ValueError('摘要不接受联网参数。')
    allowed={'search':{'action','batch_id','item_id','query'},'fetch':{'action','batch_id','item_id','url'},
        'summary':{'action','batch_id','item_id'},'batch_start':{'action','batch_id'},
        'batch_status':{'action','batch_id','offset','limit'}}[data.action]
    if set(request)-allowed:raise ValueError('调查动作字段不匹配。')
    service=service or BatchService()
    address=service.authorize(principal,False)
    if data.action in ('batch_start','batch_status'):
        if data.action=='batch_start':
            from app.company_research import handle_company_research
            return handle_company_research(principal,{'action':'company_start','batch_id':str(data.batch_id)},batch_service=service)
        store=research_store or ResearchStore()
        from app.company_research import CompanyResearchStore,handle_company_research
        unified=CompanyResearchStore();job=unified.find_batch(principal.userid,str(data.batch_id))
        if job:
            service.store.get(principal.userid,address,str(data.batch_id))
            return handle_company_research(principal,{'action':'company_status','job_id':str(job['id']),
                'offset':data.offset,'limit':data.limit},store=unified)
        return _batch_status(store.get(principal.userid,address,str(data.batch_id)),data.offset,data.limit)
    batch=service.store.get(principal.userid,address,str(data.batch_id))
    item=next((r for r in batch['items'] if r['id']==data.item_id),None)
    if item is None: raise ValueError('本批次没有指定公司，请读取当前批次。')
    if not item['input'].get('company_name','').strip():raise ValueError('缺少公司名称，不能开始定向调查。')
    query=compose_company_query(item['input']['company_name'],data.query) if data.action=='search' else ''
    return run_scoped_research(principal.userid,batch['id'],item,data.action,query,data.url)


def compose_company_query(company,query):
    company=' '.join(unicodedata.normalize('NFKC',str(company or '')).split())
    query=' '.join(unicodedata.normalize('NFKC',str(query or '')).split())
    norm=lambda value:''.join(ch for ch in value.casefold() if ch.isalnum())
    if not company:return query[:1000]
    return (query if norm(company) in norm(query) else f'{company} {query}')[:1000]


def generation_evidence(actor,batch_id,item):
    # No prior research is a legitimate sparse-evidence writing task; no Node call needed.
    directory=ROOT/'.private'/'mail_research'/hashlib.sha256(actor.encode()).hexdigest()[:32]
    if not directory.exists():return {}
    result=run_scoped_research(actor,batch_id,item,'summary')
    if not result.get('success'):
        raise ValueError('调查摘要暂不可读取，请保留当前建议并联系管理员。')
    return result.get('evidence',{})


def unified_batch_evidence(actor,batch_id,item):
    from app.company_research import CompanyResearchStore,CompanyTarget,targets_key
    directory=ROOT/'.private'/'mail_research'/hashlib.sha256(actor.encode()).hexdigest()[:32]
    if not directory.exists():return None
    job=CompanyResearchStore().find_batch(actor,str(batch_id))
    if not job:return None
    target=CompanyTarget(**{key:item['input'].get(key,[] if key=='target_roles' else '') for key in
        ('company_name','website','business_purpose','target_roles','country')}).model_dump()
    target['origin_batch_id']=str(batch_id)
    row=next((row for row in job['items'] if targets_key(row)==targets_key(target)),None)
    if not row:return {}
    if row['state']!='completed':raise ValueError('公司调查尚未完成核对，请先完成company_step或明确改为不引用调查资料。')
    evidence=dict(row.get('evidence') or {});evidence.pop('review_packet',None);evidence.pop('research',None)
    return evidence
