import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
"""Read-only experiment analysis; writes a separate report, never CRM."""
import json
from collections import Counter
from pathlib import Path
from lead_scoring.icp import grade

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'artifacts/icp-ten-release-20261114'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def short(values):return values[0] if len(set(values))==1 else ' / '.join(values)
rows=read(ROOT/'artifacts/scoring-comparison-10/frozen-inputs.json')
previous=read(ROOT/'artifacts/scoring-comparison-10/test-results.json')
e2=read(ROOT/'artifacts/scoring-comparison-10/candidate-e2/full/results.json')
frozen=read(OUT/'frozen/results.json');enriched=read(OUT/'enriched/results.json')
records=[]
for row in rows:
 key=row['key'];name=row['evidence']['company'];f=frozen[name];e=enriched[name]
 docs=read(OUT/'enriched'/name.replace(' ','-')/'evidence.json')['documents']
 assert grade(f['raw'],row['evidence']['documents'])==f['decision']
 assert grade(e['raw'],docs)==e['after']
 def signature(raw,d):
  demand='unknown' if 'demand' in d['invalid_fields'] else raw.get('demand',{}).get('value','unknown')
  return [d['validated_states'],d['prior'],demand]
 record=dict(company=name,V4=short([previous[f'{key}:V4:{n}']['decision']['ai_lead_tier'] for n in (1,2,3)]),
 B=short([previous[f'{key}:facts:{n}']['decision']['B'] for n in (1,2,3)]),
 C=short([previous[f'{key}:facts:{n}']['decision']['C'] for n in (1,2,3)]),
 E2=short([e2[f'{key}:{n}']['decision']['route'] for n in (1,2,3)]),
 frozen=f['decision']['subgrade'],enriched=e['after']['subgrade'],
 arbitration=e['after']['needs_arbitration'],invalid_fields=e['after']['invalid_fields'],
 grading_inputs_changed=signature(f['raw'],f['decision'])!=signature(e['raw'],e['after']))
 records.append(record)
audit=[]
for phase in ('frozen','enriched'):
 audit.extend(json.loads(s) for s in (OUT/phase/'responses.jsonl').read_text(encoding='utf-8').splitlines())
priorities={'Medisca Inc.','ProRx LLC','Empower Pharmacy','BSP Pharmaceuticals SpA','LABORATORIOS INDUFAR'}
summary=dict(companies=10,completed_grades=20,calls=len(audit),
 tokens={k:sum((a.get('usage') or {}).get(k,0) or 0 for a in audit) for k in ('prompt_tokens','completion_tokens','total_tokens')},
 failed_truncated_responses=sum(a['finish_reason']=='length' for a in audit),
 frozen_distribution=dict(Counter(r['frozen'] for r in records)),enriched_distribution=dict(Counter(r['enriched'] for r in records)),
 arbitration_companies=sum(r['arbitration'] for r in records),
 user_priority_reference=dict(total=5,frozen_A_or_S=sum(r['company'] in priorities and r['frozen'] in {'A','S'} for r in records),
 enriched_A_or_S=sum(r['company'] in priorities and r['enriched'] in {'A','S'} for r in records)),
 readiness='可离线辅助试用，不满足无人值守或正式CRM替换条件',records=records)
assert len(audit)==45 and summary['tokens']['total_tokens']==351983
(OUT/'comparison-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
table='\n'.join('|'+ '|'.join(str(r[k]) for k in ('company','V4','B','C','E2','frozen','enriched'))+'|' for r in records)
report='''# 十家回归测试与投入使用评估

## 结论

可以作为离线辅助分级/补证工具试用，暂不适合无人值守或覆盖正式CRM等级。20个新等级均完成程序重算及字符串引文校验，但补证组9/10家公司带规则外信号仲裁标记，且硬反证、弱需求及主体角色仍有语义判断风险。没有开展全新公司盲测或2–3周影子运行，不能宣布准确率已达标。

## 对照

|公司|V4历史三轮|B两维历史|C三维历史|E2历史|新ICP原证据|新ICP补证后|
|---|---|---|---|---|---|---|
'''+table+'''

旧V4等级衡量与新ICP状态不同，B/C/E2是联系人投入路由，不能按字母高低直接比较。历史值三轮相同合并显示，不同则逐次列出；新组每家仅一次，不评价重复稳定性。旧模型输出、人工标签及成交跟进均未输入新模型。

## 资料与规则各自改变了什么

- 同原冻结资料，新ICP保留El-Peptido为B1而非旧V4 Exclude，保留BSP技术合作线索；未知成为B2而非低价值。对协会给C，但这仅表示当前ICP不匹配假设，不删除线索或自动触达。
- 新规则不变，补证后Medisca B2→A、AccuMix B2→B1、INDUFAR B1→A；这些变化来自字段/需求线索更新，不能全算成规则改善。
- BSP A→B1：冻结组把总体扩产当弱需求，补证组需求为unknown。四个状态字段虽没变，但demand改变，仍是判级输入变化。旧runner的field_changed只对比四状态，容易误报；本报告按四状态＋先验＋有效需求重算变化标记。
- 用户明确优先的5家，冻结组3家A/S，补证组4家A/S；BSP仍B1。这里只是5个已知正例的命中计数，不是总体准确率；其他5家没有新策略独立人工答案。
- Medisca本次补证未选择正文页，升级依据来自新增搜索文本，不能称为本轮官网正文独立核实。AccuMix、INDUFAR也存在读取失败或仅搜索片段支持的情况。引文字符串成立不能替代来源和语义核实。

## 正文与失败处理

每家一次IQS Basic，10份搜索返回缓存保留；4家异常重跑复用了搜索缓存，没有重复搜索。最终保存11条页面读取记录，7条有文本，其中1条仅124字符，达到200字符的6条。其余4条读取失败。异常重试可能重复读取同页，因此最终11条不等于累计网络请求数。未把失败说成公司无业务。

首轮3次选页及1次字段提取因输出预算截断；仅补跑异常对象。失败usage计入总数。选页输出预算由2000提高到4000，字段仍12000；属于响应预算修正，不改判级规则。本地子进程输出编码已指定UTF-8，详细读取状态由保存文件核对。

本轮补证字段提取使用完整归档文本，未直接使用仍有HYTN字段差异的增量压缩方案。后者暂作为单独输入优化实验，不能声称本轮验收了压缩无损。

## 为什么暂不正式投入

1. 9家公司触发仲裁，超出“日常只处理少量边界”的预期。需区分常规风险/质量要求与真正未覆盖商业模式，不得简单关掉新信号通道以降低仲裁率。
2. 弱需求定义仍会把总体扩产与具体多肽需求混淆，BSP已经出现实际等级变化。需把项目层级与需求证据状态写得更明确。
3. 协会身份支持信息角色，但能否据此确认所有合作路径不符合仍需检查，C必须由硬反证支持，不能把缺采购信息当反证。
4. 多处结果仍主要依赖搜索文本，正文获取与主体核实未完全闭合。应标来源层级和待核实条件，避免A被误当成交或合规保证。

建议允许：离线输出等级、依据、缺口、仲裁信号，供业务辅助；不自动发信、不覆盖用户既有销售优先、不自动更新规则。正式替换前，只修弱需求/新信号仲裁边界与引用来源状态，再用全新样本及独立业务答案验收；不再围绕已知10家追求全升A。

## 成本与验证

冻结组10次调用105912 tokens；补证组35次（含4条截断及后续补跑）246071 tokens。合计45次、351983 tokens，输入174660、输出177323。IQS 10次Basic另计费用，无Advanced，不据token猜人民币账单。

验证：20条等级用相同配置重算通过；当前判级5项测试通过。字段枚举/JSON并未接受完整独立语义核验，valid引用不是准确率。计划、引用、原模型返回、失败记录均可回溯；没有改原表、CRM、线上V4或发信。
'''
(OUT/'十家对照与试用评估.md').write_text(report,encoding='utf-8')
print(json.dumps({k:v for k,v in summary.items() if k!='records'},ensure_ascii=False))
