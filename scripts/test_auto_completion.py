import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
"""Live DeepSeek decisions with cached network evidence, no new IQS or fetch."""
import json,argparse,subprocess,hashlib
from pathlib import Path
from lead_scoring import research_runtime as infra
from lead_scoring.icp import PROMPT,grade
from lead_scoring.evidence_flow import TRIAGE,run_flow

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'artifacts/auto-completion-live-20261114'
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--live',action='store_true');args=parser.parse_args()
 OUT.mkdir(exist_ok=True)
 rows=json.loads((ROOT/'artifacts/scoring-comparison-10/frozen-inputs.json').read_text(encoding='utf-8'))
 evidence=next(r['evidence'] for r in rows if r['key']=='2')
 saved=ROOT/'artifacts/gap-research-20261114/medisca'
 pages=json.loads((saved/'pages/pages.json').read_text(encoding='utf-8'))
 cache=json.loads((saved/'search.json').read_text(encoding='utf-8'))
 infra.base.setup.load_env(verbose=False);client=infra.base.fill.client().with_options(timeout=180,max_retries=0)
 cfg,_=infra.iqs.load_env() if args.live else ({},None)
 live_reads=[];live_searches=[]
 def ask(step,payload,limit):
  r=client.chat.completions.create(model='deepseek-flash',temperature=0,max_tokens=limit,response_format={'type':'json_object'},messages=[{'role':'system','content':TRIAGE if step=='triage' else PROMPT},{'role':'user','content':json.dumps(payload,ensure_ascii=False)}])
  record=dict(step=step,usage=r.usage.model_dump() if r.usage else None,finish_reason=r.choices[0].finish_reason,content=r.choices[0].message.content,output_limit=limit)
  with (OUT/'responses.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(record,ensure_ascii=False)+'\n')
  return infra.base.fill.parse_json(record['content']),r.usage.total_tokens if r.usage else 0
 def read(url):
  page=next((p for p in pages if p['url'].rstrip('/')==url.rstrip('/')),None)
  from_cache=page is not None
  if page is None and args.live:
   dest=OUT/hashlib.sha256(url.encode()).hexdigest()[:16];dest.mkdir(exist_ok=True)
   inp=dest/'input.json';inp.write_text(json.dumps({'urls':[url]}),encoding='utf-8')
   subprocess.run(['node',str(ROOT/'scripts/fetch_gap_pages.mjs'),str(inp),str(dest)],capture_output=True,encoding='utf-8',errors='replace',timeout=90)
   output=dest/'pages.json';value=json.loads(output.read_text(encoding='utf-8')) if output.exists() else []
   live_reads.append(url);page=value[0] if value else None
  if page is None:return {'error':'cache_miss，回放不进行实时抓取'}
  return dict(text=page.get('result',{}).get('research_text',''),title=page.get('result',{}).get('title',''),url=url,cache_replay=from_cache)
 def search(query):
  body=infra.iqs.iqs_search(query,cfg['IQS_API_KEY'],'GlobalBasic',6,cfg.get('IQS_ENDPOINT',infra.iqs.DEFAULT_ENDPOINT)) if args.live else cache['response']
  if args.live:
   live_searches.append(query);(OUT/'search.json').write_text(json.dumps(dict(query=query,response=body),ensure_ascii=False,indent=2),encoding='utf-8')
  return [dict(url=x.get('link',''),title=x.get('title',''),text=x.get('mainText') or x.get('snippet') or x.get('summary') or '',source_kind='live_search_text' if args.live else 'cached_search_replay') for x in body.get('pageItems',[])]
 (OUT/'protocol.json').write_text(json.dumps(dict(input=evidence,triage_prompt=TRIAGE,extract_prompt=PROMPT,token_budget=60000,max_model_calls=3,max_reads=2,max_searches=1,live_enabled=args.live,scope='真实模型规划；默认缓存回放，--live才对缓存未命中进行受控联网'),ensure_ascii=False,indent=2),encoding='utf-8')
 try:result=run_flow(evidence,ask,search,read,finalize=grade,extract_prompt=PROMPT)
 except Exception as exc:result={'error':type(exc).__name__}
 (OUT/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
 a=[json.loads(s) for s in (OUT/'responses.jsonl').read_text(encoding='utf-8').splitlines()]
 summary=dict(status=result.get('status'),grade=(result.get('decision') or {}).get('subgrade'),model_calls=len(a),search_attempts=result.get('search_calls'),read_attempts=result.get('read_calls'),live_searches=len(live_searches),live_fetches=len(live_reads),tokens={k:sum((v.get('usage') or {}).get(k,0) or 0 for v in a) for k in ('prompt_tokens','completion_tokens','total_tokens')},error=result.get('error'))
 (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(summary))
if __name__=='__main__':main()
