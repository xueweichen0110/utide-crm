"""Bounded, callback-driven first-pass evidence completion. No production writes."""
import copy,json,hashlib

TRIAGE='''检查公司公开证据是否足以提取ICP字段，不给等级。Utide是多肽原料与技术服务供应方。
若已有明确多肽具体页面但摘要不对应，优先read该候选原URL；无合适线索才search。
搜索为公司名＋一个业务问题，不堆条件。同名仍不确定则标缺口，不猜官网。
渠道候选重点补：多肽原料业务、实际进口/分销/分装活动、药房/药企下游范围，不能只收集规模和认证。优先读取具体业务正文。质量风险原文保留，缺证据仍可未知。
只输出JSON {"action":"ready/read/search","urls":[],"query":"","missing":""}。
页面须来自documents的真实HTTPS URL，已读失败页面不重复。读过正文仍缺资料可以保留未知，不无限补搜。'''

def run_flow(evidence,ask,search,read,*,token_budget=60000,max_reads=2,max_searches=1,max_model_calls=3,finalize=None,extract_prompt='',cached_raw=None,cached_evidence_hash=None):
    docs=copy.deepcopy(evidence['documents']);trace=[];used=0;calls=0;searches=0;reads=0;attempted=set()
    original_hash=hashlib.sha256(json.dumps(evidence,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    def result(status,raw=None,decision=None):
        return dict(status=status,company=evidence['company'],documents=docs,trace=trace,
            model_calls=calls,search_calls=searches,read_calls=reads,observed_tokens=used,
            raw=raw,decision=decision,evidence_hash=original_hash,
            missing='预算不足，本条未评级；保留已存资料等待补证，不将技术停止当作B2或C' if status!='completed' else '')
    def invoke(step,payload,prompt,cap):
        nonlocal calls,used
        # Conservative byte reservation, not a provider tokenizer or price estimate.
        # Conservative estimate only: bytes are not tokens. Actual usage remains authoritative.
        estimate=(len(json.dumps(payload,ensure_ascii=False).encode())+len(prompt.encode())+1)//2+1024
        allowance=min(cap,token_budget-used-estimate)
        if calls>=max_model_calls or allowance<(4000 if step=='extract' else 512):return None
        raw,tokens=ask(step,payload,int(allowance));calls+=1;used+=tokens
        trace.append(dict(step=step,observed_tokens=tokens,output_limit=allowance))
        return raw
    for _ in range(max(0,max_model_calls-1)):
        brief=[dict(id=d['id'],url=d['url'],title=d.get('title',''),text=d['text'][:500],source_kind=d.get('source_kind','unknown')) for d in docs]
        choice=invoke('triage',dict(company=evidence['company'],documents=brief,attempted_urls=sorted(attempted),search_remaining=max_searches-searches,read_remaining=max_reads-reads),TRIAGE,6000)
        if choice is None:return result('budget_exhausted')
        action=choice.get('action');trace.append(dict(step='evidence_plan',plan=choice))
        if action=='ready':break
        if action=='search' and searches<max_searches:
            query=choice.get('query','')
            if not isinstance(query,str) or not query.strip():break
            candidates=search(query);searches+=1
            for d in candidates:
                if d.get('url') and d.get('text') and not any(v['url']==d['url'] and v['text']==d['text'] for v in docs):
                    docs.append(dict(d,id=f'D{len(docs)+1}'))
            continue
        if action=='read' and reads<max_reads:
            count_before=len(docs)
            requested=choice.get('urls',[])
            if not isinstance(requested,list):break
            allowed={d['url'] for d in docs}
            for url in requested:
                if reads>=max_reads:break
                if not isinstance(url,str) or url not in allowed or not url.startswith('https://') or url in attempted:continue
                attempted.add(url);reads+=1
                try:
                    page=read(url)
                    if page.get('text'):
                        docs.append(dict(page,id=f'D{len(docs)+1}',url=url,source_kind='fetched_body'))
                    else:trace.append(dict(step='read_failed',url=url,reason=page.get('error','正文为空')))
                except Exception as exc:trace.append(dict(step='read_failed',url=url,reason=type(exc).__name__))
            if len(docs)>count_before:break
            continue
        break
    current=dict(company=evidence['company'],documents=docs)
    same=hashlib.sha256(json.dumps(current,ensure_ascii=False,sort_keys=True).encode()).hexdigest()==cached_evidence_hash
    if cached_raw is not None and same:
        trace.append(dict(step='reuse_fields'));raw=cached_raw
    else:
        raw=invoke('extract',current,extract_prompt,12000)
        if raw is None:return result('budget_exhausted')
    decision=finalize(raw,docs) if finalize else None
    # Spend the existing spare search/call on a concrete channel gap, not a new budget.
    metadata=decision if isinstance(decision,dict) else {}
    def raw_state(key):
        field=raw.get(key)
        return field.get('state','未知') if isinstance(field,dict) else '未知'
    states=metadata.get('channel_states') or {k:raw_state(k) for k in ('peptide_raw_material','channel_operations','downstream_coverage')}
    identity=metadata.get('validated_states',{}).get('identity',raw_state('identity'))
    query=None
    if identity=='确认符合' and states.get('channel_operations')=='确认符合' and states.get('downstream_coverage')=='确认符合':
        if states.get('peptide_raw_material')=='未知':query=evidence['company']+' peptide API'
        elif metadata.get('id')=='channel_structural' and metadata.get('quality_risk_state')=='未知':
            query=evidence['company']+' FDA warning letter'
    if query and searches<max_searches and calls<max_model_calls and used+len(json.dumps(docs,ensure_ascii=False).encode())+len(extract_prompt.encode())+2048<token_budget:
        searches+=1
        try:
            candidates=search(query)
            before=len(docs)
            for d in candidates:
                if d.get('url') and d.get('text') and not any(v['url']==d['url'] and v['text']==d['text'] for v in docs):
                    docs.append(dict(d,id=f'D{len(docs)+1}'))
            trace.append(dict(step='channel_gap_search',query=query,new_documents=len(docs)-before))
            if len(docs)>before:
                updated=invoke('extract',dict(company=evidence['company'],documents=docs),extract_prompt,12000)
                if updated is not None:
                    raw=updated;decision=finalize(raw,docs) if finalize else None
                else:trace.append(dict(step='supplement_unprocessed',reason='补证后剩余预算不足，保留原字段'))
        except Exception as exc:
            trace.append(dict(step='channel_gap_failed',reason=type(exc).__name__,retained_previous_fields=True))
    return result('completed',raw,decision)
