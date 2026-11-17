"""Compact-input experiment; original frozen evidence and outputs stay unchanged."""
import json,re,time,hashlib,csv
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
import verify_company_entities_30 as original
from collections import Counter

SOURCE=original.OUT
OUT=SOURCE/'compact-evaluation'
def compact(inp):
    groups={}
    for e in inp['evidence']:groups.setdefault(e['id'].split('-')[0],[]).append(e)
    terms=[x for x in re.findall(r'[a-z]{3,}',inp['company_name'].lower()) if x not in ('the','and','inc','llc','company','pharmacy')]
    def score(e):
        t=e['text'].lower()
        return sum(3 for word in terms if word in t)+sum(1 for word in ('address','contact','located','founded','about','phone','our company','our pharmacy') if word in t)+bool(re.search(r'\d{3}[) .-]+\d{3}[ .-]+\d{4}',t))
    page=max(groups,key=lambda k:max(score(e) for e in groups[k]))
    ordered=sorted(groups[page],key=score,reverse=True)
    chosen=[];seen=set()
    for e in ordered:
        norm=re.sub(r'\s+',' ',e['text']).strip()
        if norm in seen:continue
        seen.add(norm);chosen.append(e)
        if len(chosen)==3:break
    return dict(company_name=inp['company_name'],candidate=inp['candidate'],evidence=chosen,search_candidates=[dict(url=x['url'],title=x['title'],text=x['text'][:400]) for x in inp['search_candidates']])

def validate(raw,inp):
    j=json.loads(json.dumps(raw));valid={e['id']:e['text'] for e in inp['evidence']};ids=j.get('evidence_ids',[]);flags=[]
    if not isinstance(ids,list) or not ids or any(not isinstance(x,str) or x not in valid for x in ids):
        flags.append('证据编号缺失或无效');j['status']='待确认'
    text=' '.join(valid[x] for x in ids if isinstance(x,str) and x in valid) if isinstance(ids,list) else ''
    for field in ('legal_name','address','phone'):
        value=j.get(field,'')
        if value and (not isinstance(value,str) or value.casefold() not in text.casefold()):j[field]='';flags.append(field+'未在所引原文中找到，已留空')
    if j.get('status') not in ('官网与名称吻合','待确认','存在冲突'):j['status']='待确认';flags.append('状态不合法')
    return j,flags

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    frozen=json.loads((SOURCE/'entity-inputs.json').read_text(encoding='utf-8'))
    baseline=json.loads((SOURCE/'entity-results.json').read_text(encoding='utf-8'))
    inputs={k:compact(v) for k,v in frozen.items() if v['evidence']}
    (OUT/'inputs.json').write_text(json.dumps(inputs,ensure_ascii=False,indent=2),encoding='utf-8')
    original.runner.base.setup.load_env(verbose=False);client=original.runner.base.fill.client().with_options(timeout=120,max_retries=0)
    path=OUT/'results.json';results=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    def call(inp):
        start=time.time();r=client.chat.completions.create(model='deepseek-flash',temperature=0,messages=[{'role':'system','content':original.PROMPT},{'role':'user','content':json.dumps(inp,ensure_ascii=False)}])
        raw=original.runner.base.fill.parse_json(r.choices[0].message.content);j,flags=validate(raw,inp)
        return dict(raw=raw,judgement=j,validation_flags=flags,usage=r.usage.model_dump() if r.usage else None,elapsed_seconds=round(time.time()-start,3))
    def one(k):
        first=call(inputs[k]);calls=[first];fallback=first['judgement']['status']!='官网与名称吻合' or bool(first['validation_flags'])
        final=first
        if fallback:
            try:final=call(frozen[k]);calls.append(final)
            except Exception as e:return k,dict(first=first,final=first,calls=calls,fallback=True,error=type(e).__name__)
        return k,dict(first=first,final=final,calls=calls,fallback=fallback)
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs={pool.submit(one,k):k for k in inputs if k not in results or results[k].get('error')}
        for f in as_completed(jobs):
            k=jobs[f]
            try:k,v=f.result();results[k]=v
            except Exception as e:results[k]={'error':type(e).__name__}
            path.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8');print('completed',sum('final' in v for v in results.values()),'/15',flush=True)
    valid=[k for k in inputs if 'final' in results[k]]
    def tokens(us):return {field:sum((u or {}).get(field,0) or 0 for u in us) for field in ('prompt_tokens','completion_tokens','total_tokens')}
    before=tokens([baseline[k].get('usage') for k in valid]);first=tokens([results[k]['first'].get('usage') for k in valid]);after=tokens([c.get('usage') for k in valid for c in results[k]['calls']])
    stats=dict(companies=len(valid),baseline_tokens=before,compact_first_tokens=first,including_fallback_tokens=after,saving_fraction=round(1-after['total_tokens']/before['total_tokens'],4),fallback_cases=sum(results[k]['fallback'] for k in valid),compact_same_status=sum(results[k]['first']['judgement']['status']==baseline[k]['judgement']['status'] for k in valid),final_same_status=sum(results[k]['final']['judgement']['status']==baseline[k]['judgement']['status'] for k in valid),baseline_flags=sum(len(baseline[k].get('validation_flags',[])) for k in valid),first_flags=sum(len(results[k]['first']['validation_flags']) for k in valid),final_flags=sum(len(results[k]['final']['validation_flags']) for k in valid))
    (OUT/'summary.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf-8')
    with (OUT/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['编号','公司','原状态','精简首轮状态','是否补全量','最终状态','原Token','精简首轮Token','含补全Token','原疑点','精简疑点','最终疑点','最终校验'])
        for k in valid:
            r=results[k];b=baseline[k];w.writerow([k,frozen[k]['company_name'],b['judgement']['status'],r['first']['judgement']['status'],r['fallback'],r['final']['judgement']['status'],b['usage']['total_tokens'],r['first']['usage']['total_tokens'],sum(c['usage']['total_tokens'] for c in r['calls']),b['judgement'].get('ambiguity'),r['first']['judgement'].get('ambiguity'),r['final']['judgement'].get('ambiguity'),' / '.join(r['final']['validation_flags'])])
    report=['# 主体核实精简输入对照','',json.dumps(stats,ensure_ascii=False,indent=2),'',
'同15条可读资料、同DeepSeek模型、temperature=0、同判断提示词与输出字段。保留旧结果，不新检索。按名称和身份线索选择一个页面最多3段原文，去除完全重复片段；搜索候选全部保留URL/标题，每条文字最多400字符。未做自由摘要，也未关闭推理或减少输出字段，便于隔离输入压缩影响。',
'', '精简状态未确认或任一事实字段引用校验失败时，再用原全量输入调用，成本包含补充调用。不是联网再抓页面，只是逐步释放已冻结资料。15条无可读证据记录不调用模型，原状态不变。',
'', '同状态不代表同准确率；需检查疑点是否漏掉、事实和证据是否仍支持结论。原版仅一次运行，模型随机波动不能完全排除。结果未写回原表或CRM。']
    (OUT/'report.md').write_text('\n'.join(report),encoding='utf-8');print(json.dumps(stats,ensure_ascii=True))
if __name__=='__main__':main()
