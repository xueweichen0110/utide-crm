"""Current research adapters; imports do not read secrets or start network calls."""
import json,os,re,urllib.request,urllib.error,time
from pathlib import Path
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
DEFAULT_ENDPOINT='https://cloud-iqs.aliyuncs.com/search/unified'
def load_env(path=None):
    legacy=Path('C:/Users/sailo/WorkBuddy/智能表格线索导入客户')
    paths=[Path(path)] if path else [Path(os.environ['UTIDE_RESEARCH_ENV'])] if os.environ.get('UTIDE_RESEARCH_ENV') else [ROOT/'lead_scoring/.env',legacy/'scripts/enrich/.env',legacy/'.env',ROOT/'.env']
    cfg={};loaded=''
    for p in paths:
        if not p.is_file():continue
        for line in p.read_text(encoding='utf-8-sig').splitlines():
            line=line.strip().removeprefix('export ')
            if not line or line.startswith('#') or '=' not in line:continue
            k,v=line.split('=',1);cfg.setdefault(k.strip(),v.strip().strip('"').strip("'"))
        if not loaded:loaded=str(p)
    for k,v in os.environ.items():
        if k.startswith(('DEEPSEEK_','KIMI_','IQS_')):cfg[k]=v
    return cfg,loaded
def setup_env(verbose=False):
    cfg,_=load_env()
    for k,v in cfg.items():
        if k.startswith(('DEEPSEEK_','KIMI_','IQS_')):os.environ.setdefault(k,v)
    return bool(os.getenv('DEEPSEEK_API_KEY') or os.getenv('KIMI_API_KEY'))
def client():
    from openai import OpenAI
    return OpenAI(api_key=os.getenv('DEEPSEEK_API_KEY') or os.getenv('KIMI_API_KEY'),base_url=os.getenv('DEEPSEEK_BASE_URL') or os.getenv('KIMI_BASE_URL') or 'https://api.deepseek.com')
def parse_json(text):
    text=re.sub(r'^```(?:json)?\s*|\s*```$','',text.strip())
    value=json.loads(text)
    if not isinstance(value,dict):raise ValueError('Expected JSON object')
    return value
def model_stage_options(step,requested_limit):
    """Simple routing emits JSON without hidden thinking; extraction unchanged."""
    caps={'triage':1800,'context':3000,'query_generation':4000}
    if step in caps:
        return {'max_tokens':min(requested_limit,caps[step]),'extra_body':{'thinking':{'type':'disabled'}}}
    if step=='extract':
        return {'max_tokens':min(requested_limit,12000),'reasoning_effort':'low','extra_body':{'thinking':{'type':'enabled'}}}
    if step=='complex_review':
        return {'max_tokens':min(requested_limit,24000),'reasoning_effort':'high','extra_body':{'thinking':{'type':'enabled'}}}
    return {'max_tokens':requested_limit}
def iqs_search(query,key,engine,num,endpoint=DEFAULT_ENDPOINT,timeout=35):
    body={'query':query,'engineType':engine}
    if engine!='GlobalAdvanced':
        body.update(contents={'mainText':True,'markdownText':False,'summary':False,'rerankScore':True},advancedParams={'numResults':str(num)})
    request=urllib.request.Request(endpoint,data=json.dumps(body,ensure_ascii=False).encode(),method='POST',headers={'Authorization':'Bearer '+key,'Content-Type':'application/json; charset=utf-8'})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request,timeout=timeout) as response:return json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as exc:
            if attempt or exc.code not in {429,500,502,503,504}:raise
        except (urllib.error.URLError,TimeoutError):
            if attempt:raise
        time.sleep(0.5)

# Compatibility shape for current CLI adapters, without historical evaluation imports.
base=SimpleNamespace(setup=SimpleNamespace(load_env=setup_env),fill=SimpleNamespace(client=client,parse_json=parse_json))
iqs=SimpleNamespace(load_env=load_env,iqs_search=iqs_search,DEFAULT_ENDPOINT=DEFAULT_ENDPOINT)
