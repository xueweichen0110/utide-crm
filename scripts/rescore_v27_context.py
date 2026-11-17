import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
"""Classify only existing signals; regrade all twenty without new search."""
import json,threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
from lead_scoring import research_runtime as infra
from lead_scoring.icp_context import evaluate,VERSION
from lead_scoring.icp import FIELD_GUIDANCE

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'artifacts/v27-context-rescore-20261114'
PROMPT='''将已有ICP规则外信号归入字段，不给分、不评级、不编写新事实。Utide是多肽供应方公司。
常规字段枚举：quality_credentials质量资质/检查/许可；production_capability产能/设施/无菌等技术能力；
product_modality产品路线如基因治疗/抗体/药品用途；ownership集团隶属；market_channels地区/物流/网络/会员；
financial_risk诉讼/上市/资产处置等一般经营风险；project_stage项目阶段/历史迁址/扩建；procurement_constraints已说明但不互相冲突的具体采购限制。
需仲裁：entity_conflict同名不同实体混用；project_conflict同一项目相同时间口径下状态矛盾且不能解释；
procurement_conflict与既有采购路径发生直接冲突；novel这些字段确实无法覆盖的新合作模式或实质决策信号。
历史与当前状态不同不自动矛盾；集团隶属不证明集团统一采购；纯减重或GLP-1基因治疗不证明多肽采购。
单个问题只有信息缺失时用对应常规字段保留未知，不把缺信息当novel；反之明确实体冲突不能强行归常规以减少仲裁。
只能根据原始信号和所附原文，逐条归类。输出JSON {"contexts":[{"signal_index":0,"category":"枚举","reason":"简短中文理由"}]}。
每条信号恰好一条，不得删除或合并遗漏。原文可能不支持信号时说明，不伪造引用。
新增常规分类枚举：entity_relationships主体关系；business_roles多业务角色；organizational_size组织规模。按下面字典细化事实边界，reason指出缺失的主体/项目/日期等，不能凭标签差异推定冲突。'''+FIELD_GUIDANCE

def main():
 OUT.mkdir(exist_ok=True);source=ROOT/'artifacts/v27-random20-20261114/results.json';records=json.loads(source.read_text(encoding='utf-8'))
 infra.base.setup.load_env(verbose=False);client=infra.base.fill.client().with_options(timeout=160,max_retries=0);lock=threading.Lock()
 def one(row,record):
  signals=record['raw'].get('uncovered_signals',[])
  if not signals:return []
  response=client.chat.completions.create(model='deepseek-flash',temperature=0,max_tokens=5000,response_format={'type':'json_object'},messages=[{'role':'system','content':PROMPT},{'role':'user','content':json.dumps(dict(company=record['company'],signals=[dict(signal_index=i,**s) for i,s in enumerate(signals)]),ensure_ascii=False)}])
  value=dict(row=row,company=record['company'],usage=response.usage.model_dump() if response.usage else None,finish_reason=response.choices[0].finish_reason,content=response.choices[0].message.content)
  with lock:
   with (OUT/'responses.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(value,ensure_ascii=False)+'\n')
  result=infra.base.fill.parse_json(value['content']);return result['contexts']
 p=OUT/'classifications.json';classes=json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}
 with ThreadPoolExecutor(max_workers=3) as pool:
  jobs={pool.submit(one,k,v):k for k,v in records.items() if k not in classes}
  for future in as_completed(jobs):
   key=jobs[future]
   try:classes[key]=future.result()
   except Exception as exc:classes[key]=[]
   p.write_text(json.dumps(classes,ensure_ascii=False,indent=2),encoding='utf-8')
   print('classified',len(classes),'/20',flush=True)
 results={k:dict(company=v['company'],sample=v['sample'],raw=v['raw'],documents=v['documents'],before=v['decision'],decision=evaluate(v['raw'],v['documents'],classes.get(k,[]))) for k,v in records.items()}
 (OUT/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
 a=[json.loads(s) for s in (OUT/'responses.jsonl').read_text(encoding='utf-8').splitlines()]
 summary=dict(companies=20,rule_version=VERSION,arbitration_before=sum(v['decision']['needs_arbitration'] for v in records.values()),arbitration_after=sum(v['decision']['needs_arbitration'] for v in results.values()),grades_changed=[k for k,v in results.items() if v['decision']['subgrade']!=v['before']['subgrade']],signals_before=sum(len(v['raw'].get('uncovered_signals',[])) for v in records.values()),signals_after=sum(len(v['decision']['context_fields']) for v in results.values()),calls=len(a),tokens={k:sum((v.get('usage') or {}).get(k,0) or 0 for v in a) for k in ('prompt_tokens','completion_tokens','total_tokens')})
 (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8');(OUT/'protocol.json').write_text(json.dumps(dict(prompt=PROMPT,version=VERSION,scope='旧字段及证据不重提，仅补结构化上下文字段分类，再对20家重算；无新搜索或字段准确率验证'),ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(summary))
if __name__=='__main__':main()
