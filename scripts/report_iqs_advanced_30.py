import json,csv,statistics
from pathlib import Path
from collections import Counter
from report_search_entity_30 import refs,matches

ROOT=Path(__file__).resolve().parents[1]/'artifacts'
OUT=ROOT/'iqs-advanced-entity-30'
def main():
    basic=json.loads((ROOT/'iqs-entity-30/results.json').read_text(encoding='utf-8'))
    adv=json.loads((OUT/'results.json').read_text(encoding='utf-8'))
    chat=json.loads((ROOT/'chat-entity-30/results.json').read_text(encoding='utf-8'))
    assert len(adv)==30 and all('choice' in v for v in adv.values())
    assert all(adv[k]['query']==basic[k]['query'] for k in basic)
    assert all(set(v['input'])=={'company'} for v in adv.values())
    fallback_keys=[k for k,v in basic.items() if v['choice']['status'] not in ('已匹配','非公司')]
    combined={k:(adv[k] if k in fallback_keys else basic[k]) for k in basic}
    def summary(data):
        return dict(statuses=dict(Counter(v['choice']['status'] for v in data.values())),reference_count=len(refs),candidate_reference_hits=sum(any(matches(x['url'],d) for x in data[k]['candidates']) for k,d in refs.items()),released_reference_hits=sum(data[k]['choice']['status']=='已匹配' and matches(data[k]['choice'].get('website'),d) for k,d in refs.items()),validation_blocks=sum(bool(v['choice'].get('validation_error')) for v in data.values()))
    searches=json.loads((OUT/'search-cache.json').read_text(encoding='utf-8'))
    usage=[json.loads(s) for s in (OUT/'usage.jsonl').read_text(encoding='utf-8').splitlines() if s.strip()]
    totals={k:sum((r.get('usage') or {}).get(k,0) or 0 for r in usage) for k in ('prompt_tokens','completion_tokens','total_tokens','prompt_cache_hit_tokens','prompt_cache_miss_tokens')}
    stats={'Basic':summary(basic),'Advanced':summary(adv),'Basic_then_Advanced':summary(combined),'chat_search':summary(chat),'fallback_cases':len(fallback_keys),'fallback_new_released':sum(adv[k]['choice']['status']=='已匹配' for k in fallback_keys),'advanced_search_calls':len(searches),'advanced_search_mean_seconds':round(statistics.mean(v['elapsed_seconds'] for v in searches.values()),3),'deepseek_recorded_calls':len(usage),'deepseek_usage':totals}
    (OUT/'summary.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf-8')
    with (OUT/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['编号','公司','查询','Basic状态','Basic官网','Advanced状态','Advanced官网','是否触发补搜','组合状态','组合官网','参考域名','Advanced原因','程序校验','人工复核'])
        for k,v in basic.items():
            b=v['choice'];a=adv[k]['choice'];c=combined[k]['choice']
            w.writerow([k,v['input']['company'],v['query'],b['status'],b['website'],a['status'],a['website'],k in fallback_keys,c['status'],c['website'],refs.get(k,''),a['reason'],a.get('validation_error',''),'待人工核对'])
    lines=['# GlobalAdvanced官网检索与补搜评估','',
'同30条公司名称、既有冻结查询；GlobalAdvanced返回最多10条，本轮判断器只读取前8条，与Basic同口径。未使用原地区/官网。官方参数核对：https://help.aliyun.com/zh/document_detail/2883041.html 。保留全部原始响应供后续检查第9/10候选。',
'', 'Basic已匹配或识别非公司时不补搜，其余使用Advanced结果的离线组合。该策略不是合并候选再次判断，也没有换词。实际实验为全量30次Advanced，不是只执行补搜数量。',
'','```json',json.dumps(stats,ensure_ascii=False,indent=2),'```','',
'23条参考域名来自前期辅助核对，非独立盲标金标准。程序已匹配不等于人工正确；候选召回不等于主体核实。Advanced可增加召回也可能增加同名歧义，应保留待确认。Basic和聊天历史Token未保存，不可据此比较总成本。Advanced用量来自本轮接口usage，IQS费用以账单为准。',
'', '本次只评估搜索候选与匹配判断，没有完成官网正文进一步核实、业务初筛或CRM回填。']
    (OUT/'report.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps(stats,ensure_ascii=True))
if __name__=='__main__':main()
