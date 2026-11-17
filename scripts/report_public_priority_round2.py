"""Report frozen-input comparisons and two-run consistency, no network."""
import json,csv
from collections import Counter
from enrich_public_priority_30 import OUT

def main():
    rows=json.loads((OUT/'frozen-inputs.json').read_text(encoding='utf-8'))
    results=json.loads((OUT/'results.json').read_text(encoding='utf-8'))
    old=json.loads((OUT.parent/'public-priority-30/results.json').read_text(encoding='utf-8'))
    def dec(k,t,n):return results.get(f'{k}:{t}:{n}',{}).get('decision',{})
    summary={'records':len(rows),'completed_calls':sum('decision' in v for v in results.values()),'failed_calls':sum('error' in v for v in results.values()),'readable_text_records':sum(any(k.startswith('公开正文') and len(v)>150 for k,v in r['evidence'].items()) for r in rows)}
    for t in ('v4','new'):
        grade_key='ai_lead_tier' if t=='v4' else 'tier';score_key='ai_priority_score' if t=='v4' else 'score'
        paired=[r['key'] for r in rows if dec(r['key'],t,1) and dec(r['key'],t,2)]
        summary[t]={
            'run1_distribution':dict(Counter(dec(r['key'],t,1).get(grade_key,'missing') for r in rows)),
            'run2_distribution':dict(Counter(dec(r['key'],t,2).get(grade_key,'missing') for r in rows)),
            'paired':len(paired),
            'same_grade':sum(dec(k,t,1).get(grade_key)==dec(k,t,2).get(grade_key) for k in paired),
            'same_score_including_null':sum(dec(k,t,1).get(score_key)==dec(k,t,2).get(score_key) for k in paired),
            'old_to_new_evidence_run1':dict(Counter((old[r['key']]['repository_v4']['ai_lead_tier'] if t=='v4' else old[r['key']]['decision']['tier'])+' → '+str(dec(r['key'],t,1).get(grade_key,'missing')) for r in rows)),
        }
        if t=='new':
            summary[t]['same_all_dimension_scores']=sum(all(results[f'{k}:new:1']['raw'].get('dimensions',{}).get(d,{}).get('score')==results[f'{k}:new:2']['raw'].get('dimensions',{}).get(d,{}).get('score') for d in ('fit','influence','scale','leverage','signal')) for k in paired)
            summary[t]['invalid_quote_dimensions']=sum(len(dec(r['key'],'new',n).get('invalid',[])) for r in rows for n in (1,2))
    (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    lines=['# 第二轮：30条公开补全、评分对照与稳定性检查','',
'## 范围和实验控制','',
'已向「测试开发」窗口发送模块方案留档。复用原30条，不改CRM/原表/旧产物。候选网站由本聊天使用搜索工具辅助选择，再保存公开网页快照。此轮不是DeepSeek自主使用OpenClaw搜索工具的端到端验收。',
'', '每家公司冻结同一份新资料，deepseek-flash、温度0，仓库七维V4和上一轮新标准各独立运行两次。沿用原权重、提示词及证据门槛，不趁补资料调整规则。新能力白名单与主体硬门的修正不在本次对照中，因此已知规则缺陷仍可能出现。',
'', '## 数据完整度','',
'不是30条均已确认的企业：Marlene Starr原本是个人名；Mountain View、Parkside、S&R等仍存在主体匹配限制。Custom Dosing、Red River、Mark Drugs候选域名与原记录不同，核实说明随资料保留，不覆盖原值。网站自述不代表独立资质核验。',
'', 'Daleo和Avenue未取得可用正文，只能保留搜索线索/不可用状态。其余正文也可能存在导航噪声或截断；原始pages、浏览器备用读取及冻结输入均留档。并未完成所有公司的监管专项调查或采购访谈。',
'', '## 统计','', '```json',json.dumps(summary,ensure_ascii=False,indent=2),'```',
'', '## 如何解释','',
'- 旧资料→新资料、规则相同：反映证据变动与模型波动的共同结果，不能把分数上涨直接称为准确率提升。',
'- 新资料同一份、V4→新规则：比较开发路由及判断理由，两个分数含义不同，不计算简单分差作为改善幅度。',
'- 两次同资料：等级相同不代表分项稳定；null/null相同也不能视为评分能力强。只有两次重复，不能估计长期稳定性。',
'- 没有独立人工新标准答案，不输出准确率；主体待核实和证据不足不是无价值。',
'', '## 逐家对照','', '|编号|公司|旧资料V4|新资料V4两次|旧资料新标准|新资料新标准两次|新分/覆盖率（第一次）|','|---|---|---|---|---|---|---|']
    for r in rows:
        k=r['key']; a=dec(k,'v4',1);b=dec(k,'v4',2);c=dec(k,'new',1);d=dec(k,'new',2)
        lines.append(f"|{k}|{r['company']}|{old[k]['repository_v4']['ai_lead_tier']}|{a.get('ai_lead_tier','未完成')}/{b.get('ai_lead_tier','未完成')}|{old[k]['decision']['tier']}|{c.get('tier','未完成')}/{d.get('tier','未完成')}|{c.get('score')}/{c.get('coverage')}%|")
    lines += ['', '## 人工抽查发现','',
'- Amgen同资料新标准两次为73.3/A和61.7/B：规模与放大能力由3变2；公司总体规模仍被用作相关需求规模代理。不能把A解释为已证实采购机会。',
'- SmartPractice Allergen Bank仍可能凭过敏原药房业务得到B，缺少Utide能力白名单导致相关性泛化；不是应直接开发的结论。',
'- 有些原文引用被翻译、改写或拼接，严格摘录校验转为未知，影响定级。应使用固定证据ID和原文区间，程序提取原文，避免让模型重写引文。',
'- 同一模型温度0仍存在分项变化。应为每维提供具体事实锚点，先判证据条件再映射0-3；现阶段不适合依赖连续总分精细排名。',
'', '## 交付与限制','', 'comparison.csv为逐家分数/等级/覆盖及分项一致性；results.json为全部模型原始判断；frozen-protocol.json记录原始提示词和输入SHA256。当前模块仍属评估原型，未经人工标注及主体门、能力边界修正，不建议接生产。']
    (OUT/'report.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=True))
if __name__=='__main__': main()
