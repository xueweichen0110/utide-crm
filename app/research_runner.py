"""Shared bounded company research execution, independent of email and CRM."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import logging
import os
from pathlib import Path
import subprocess
import time

ROOT=Path(__file__).resolve().parents[1]
JOB_POOL=ThreadPoolExecutor(max_workers=1,thread_name_prefix='company-research-jobs')
COMPANY_WORKERS=max(1,min(5,int(os.getenv('UTIDE_RESEARCH_CONCURRENCY','3'))))
LOGGER=logging.getLogger('utide.company.research')
LOGGER.setLevel(logging.INFO)
if not LOGGER.handlers:LOGGER.addHandler(logging.StreamHandler())
LOGGER.propagate=False

def cache_paths(private_root,actor,task_id,item_id,company,task_kind='company'):
    scope=json.dumps([actor,f'{task_kind}:{task_id}',f'{item_id}:{company}'],ensure_ascii=False,separators=(',',':'))
    directory=Path(private_root)/'mail_research'/hashlib.sha256(actor.encode()).hexdigest()[:32]
    return [directory/(hashlib.sha256((kind+'\n'+scope).encode()).hexdigest()+'.json') for kind in ('search','fetch')]

def run_company_research(actor,task_id,item,*,task_kind='company'):
    started=time.monotonic()
    data={'scope':{'actor':actor,'task':f'{task_kind}:{task_id}',
        'company':f'{item["id"]}:{item["input"]["company_name"]}'},'operation':'batch_research',
        'company_name':item['input']['company_name'],'website':item['input'].get('website') or '',
        'directory':str(ROOT/'.private/mail_research')}
    try:
        result=subprocess.run([os.getenv('NODE_EXECUTABLE','node'),str(ROOT/'modules/iqs_search/runner.mjs')],
            input=json.dumps(data),capture_output=True,text=True,timeout=190,cwd=ROOT,check=False)
        if len(result.stdout)>60000:raise ValueError('large_output')
        value=json.loads(result.stdout)
        if not isinstance(value,dict):raise ValueError('invalid_output')
    except (OSError,ValueError,subprocess.TimeoutExpired):
        value={'success':False,'error':'research_unavailable_do_not_repeat'}
    metrics={'elapsed_ms':round((time.monotonic()-started)*1000),
        'result_chars':len(json.dumps(value,ensure_ascii=False)),
        'searches':len(value.get('searches',[])),'fetches':len(value.get('fetches',[]))}
    value['metrics']=metrics
    LOGGER.info('company_research_metrics %s',json.dumps(dict(metrics,
        actor_tag=hashlib.sha256(actor.encode()).hexdigest()[:16],task_id=str(task_id),
        task_kind=task_kind,item_id=item['id'],success=bool(value.get('success')))))
    return value
