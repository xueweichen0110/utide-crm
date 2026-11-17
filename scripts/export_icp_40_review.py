"""Export existing forty-company facts/evidence and five actual grading examples."""
import json,zipfile
from pathlib import Path
from datetime import datetime,timezone
from collections import Counter
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/ICP40家公司_JSON与机制_20261116';OUT.mkdir(exist_ok=True)
def load(p):return json.loads(p.read_text(encoding='utf-8'))
records=[]
overlay=load(ROOT/'artifacts/v27-context-rescore-20261114/results.json')
for batch in ('v27-random20-20261114','v27-random20-20261114-batch2'):
 p=ROOT/'artifacts'/batch;results=load(p/'results.json');sample=load(p/'sample.json')
 audit=[json.loads(s) for s in (p/'responses.jsonl').read_text(encoding='utf-8').splitlines()]
 for row in sample:
  key=str(row['row']);original=results.get(key,{});v=overlay.get(key,original) if batch=='v27-random20-20261114' else original
  docs=v.get('documents',original.get('documents',[]))
  if not docs:
   inp=p/key/'extract-input.json'
   if inp.exists():docs=load(inp).get('documents',[])
  raw=v.get('raw',original.get('raw'));decision=v.get('decision',original.get('decision'))
  index={d['id']:d for d in docs};fields={}
  if raw:
   for name in ('identity','industry','business_model','role','demand','procurement_adverse'):
    f=raw.get(name,{})
    if not isinstance(f,dict):fields[name]={'raw':f,'validation':'invalid_shape'};continue
    evidence=[]
    for e in f.get('evidence',[]):
     doc=index.get(e.get('doc_id'),{});quote=e.get('quote','')
     evidence.append(dict(e,source_url=doc.get('url'),source_title=doc.get('title'),source_kind=doc.get('source_kind','unknown'),quote_in_source=isinstance(quote,str) and bool(quote) and quote in doc.get('text','')))
    fields[name]=dict(reported_value=f.get('state',f.get('value')),validated_state=(decision or {}).get('validated_states',{}).get(name),evidence=evidence)
  intermediate=[]
  for f in (p/key).glob('*.search.json') if (p/key).exists() else []:
   value=load(f);intermediate.append(dict(query=value.get('query'),response=value.get('response')))
  item=dict(record_id=batch+':'+key,batch=batch,excel_sheet='AI客户线索筛选',excel_row=row['row'],screening_id=row['screening_id'],company=row['company'],
   status='graded' if decision else 'technical_error_ungraded',error=original.get('error'),fields=fields,
   decision=decision,original_run_decision=original.get('decision'),raw_extraction=raw,
   documents=docs,search_results=intermediate,uncovered_signals=(raw or {}).get('uncovered_signals',[]),
   context_fields=(decision or {}).get('context_fields',[]),cooperation_hypothesis=(raw or {}).get('cooperation_hypothesis'),missing=(raw or {}).get('missing'),
   failed_or_partial_model_outputs=[dict(step=a.get('step'),finish_reason=a.get('finish_reason'),content=a.get('content'),usage=a.get('usage')) for a in audit if a.get('company')==row['company']] if not decision else [],
   source_result=str((p/'results.json').relative_to(ROOT)),latest_context_source='artifacts/v27-context-rescore-20261114/results.json' if batch=='v27-random20-20261114' else None)
  records.append(item)
assert len(records)==40 and len({r['excel_row'] for r in records})==40
graded_count=sum(r['status']=='graded' for r in records);failed_count=40-graded_count
bundle=dict(schema_version='icp-review-export-v1',generated_at=datetime.now(timezone.utc).isoformat(),scope=f'两批随机40家；{graded_count}家有效评级、{failed_count}家技术异常；原始字段不修补，引用存在不等于语义成立',records=records)
(OUT/'40家公司_字段证据与评分.json').write_text(json.dumps(bundle,ensure_ascii=False,indent=2),encoding='utf-8')
examples=[]
for name in ('Boothwyn Pharmacy','Integrity Compounding Pharmacy','IV Compound Center of Wisconsin','Fractyl Health Inc.','Hybio Pharmaceutical Co., Ltd.'):
 r=next(r for r in records if r['company']==name);examples.append(r)
(OUT/'5个真实案例.json').write_text(json.dumps(examples,ensure_ascii=False,indent=2),encoding='utf-8')
mechanism='''# 当前评分机制与证据说明

这是已保存结果整理，无新搜索或模型调用。两批合计40家，36家有效评级（A4、B1两家、B2三十家）、4家技术异常未评级；没有真实S、B3、C案例，不能编造补足。第一批使用后续r2上下文重评结果，原运行decision同时保留；第二批直接使用r2自动流程。

## AI与程序分工

1. AI按公司原始名称生成查询，IQS返回候选原文。AI检查证据是否够，已有具体链接先读，没有合适线索才在预算内补搜。
2. AI提取identity、industry、business_model、role、demand、procurement_adverse并给doc_id/逐字quote，不给最终等级。
3. 程序核验quote是否在对应text，字段无有效引用降为未知；保留原报值和失败原因，不凭信息少判C。
4. 程序套版本化角色先验及等级条件。常规质量、产能、产品路线、集团关系、市场、财务、项目阶段、采购限制独立分类；只有关键冲突、真正新模式及引用问题保留仲裁/核验。

## 字段含义

|字段|含义|
|---|---|
|identity|是否对应正确公司；不是公司价值|
|industry|该主体是否有具体多肽业务交集|
|business_model|是否有Utide可承接原料或技术合作路径|
|role|实际商业职能，用于选择采购路径先验，不直接赋等级|
|demand|strong明确外采/RFQ/TT等；weak相关项目/产品等线索；unknown未知|
|procurement_adverse|是否存在明确不利采购事实/冲突，不是没找到采购联系人|

四态用于identity/industry/business_model/procurement_adverse；role及demand使用独立枚举，不能混同。validated_state只列原程序实际输出的状态字段，role/demand需结合decision.prior及invalid_fields解释，空值不是导出时重新判定。

## 等级条件：按顺序第一条命中

|条件|等级|
|---|---|
|主体未确认或硬字段矛盾|B2|
|主体确定、硬门槛有明确反证且无前置冲突|C|
|industry或business_model未知|B2|
|采购路径有不利事实/冲突或适用不利先验|B3|
|硬条件符合＋strong需求|S|
|硬条件符合＋weak需求或强正向角色先验|A|
|其他硬条件符合|B1|

硬门槛是industry/business_model。先验只支持可能采购路径，不证明独立进口、预算或订单。证据充分度单列，不作为信息量扣分；字段或规则变化才允许有解释的重判，同一字段快照＋同版本必同级，重新AI提取仍可能不同。

## 5个真实案例

### 1. Boothwyn Pharmacy：A，弱需求路径
industry和business_model均确认符合。原文称其自2024年9月开始配制GLP-1减重注射药，模型将该业务活动判为weak需求。role仍unknown、没有强先验也可由weak路径满足A。程序命中positive_prior_or_weak_need，而非S。兽药、无菌许可和认证保留常规字段，不因有这些资料就升档。该弱需求解释仍需业务核实，不代表已有采购。

### 2. Integrity Compounding Pharmacy：B1，硬匹配但需求不足
原文有GLP-1/peptide support及配制业务，模型确认两个硬字段；role未知、demand未知，未命中S/A，落default=B1。可低成本验证需求，不能称已确认买原料。无菌配制能力和所在地归常规字段。

### 3. IV Compound Center of Wisconsin：B2，不能跨公司借证据
New Berlin主体可对应，但搜索同时出现Kenosha近名药房的肽服务。程序不把另一主体肽业务当目标公司的证据，industry/business_model未知，命中hard_unknown=B2；entity_conflict保留仲裁。不得因同名就将其升为A。

### 4. Fractyl Health：B2，GLP-1相关不等于外源肽采购
模型原报industry符合，但business_model未知：证据为Rejuva胰腺基因治疗及Revita程序治疗，不证明采购外源多肽API。程序因合作路径未知判B2。industry原报本身存在技术路线解释风险，本导出未把它改成正确答案；应复核，不能据此宣称所有字段准确。

### 5. Hybio Pharmaceutical：A，强正向先验路径
本次模型提取identity、industry、business_model均确认符合，role=pharma，demand=unknown。程序套P03强正向采购路径先验，命中positive_prior_or_weak_need而给A；不是因为FDA检查或资料完整而升档，也不是已确认外采需求。FDA cGMP检查及零483信息归质量字段，不单独触发仲裁。其兼具研发生产职能，pharma与自产制造商的角色边界仍值得业务核对，不能把该次提取当不可质疑的标准答案。

每个案例的实际quote、URL、原字段和命中规则同时见本文附录完整JSON及5个真实案例.json。五个案例均成功评分；40家总数据仍保留4家失败记录，未将其删除或伪装成功。引用字符串有效只证明可回溯，不证明来源权威、时效和语义正确。独立新样本准确率与真实回复闭环尚未验收。

## 代码入口

- lead_scoring/icp.py：提示词和grade函数。
- lead_scoring/icp_rules.json：等级判定表与角色先验。
- lead_scoring/icp_context.py、icp_context_rules.json：字段分类和仲裁政策。
- lead_scoring/evidence_flow.py：预算内补证。
- lead_scoring/ICP_README.md：当前模块及版本说明。

JSON中的source_url来自相应文档；source_kind未知保留未知，不强称官网正文。原始search_results仅公开搜索返回，不含请求密钥；本包不含.env或任何凭证。
'''
counts=dict(Counter(r['decision']['subgrade'] for r in records if r['decision']))
mechanism=mechanism.replace('36家有效评级（A4、B1两家、B2三十家）、4家技术异常未评级',f'{graded_count}家有效评级、{failed_count}家技术异常未评级；当前等级分布：'+json.dumps(counts,ensure_ascii=False))
mechanism=mechanism.replace('40家总数据仍保留4家失败记录，未将其删除或伪装成功',f'40家总数据按实际修复进度保留{failed_count}家当前失败记录及原始审计来源，未伪装成功')
mechanism+='\n## 附录：5个案例完整JSON\n\n以下逐条完整嵌入，与独立案例JSON内容一致；保留原始字段、证据文档、搜索返回和判级记录，不省略或截断。\n'
for i,example in enumerate(examples,1):
 mechanism+=f'\n### 案例{i}：{example["company"]}\n\n```json\n'+json.dumps(example,ensure_ascii=False,indent=2)+'\n```\n'
(OUT/'评分机制与5个案例说明.md').write_text(mechanism,encoding='utf-8')
(OUT/'README.md').write_text(f'# 交付清单\n\n40家公司_字段证据与评分.json：40条完整记录、证据和原始提取，{graded_count}有效、{failed_count}失败。\n\n5个真实案例.json：5条成功评级案例。\n\n评分机制与5个案例说明.md：字段定义、AI/程序分工、判定顺序及完整案例JSON。\n\n导出操作不新增模型或搜索费用，数据反映最新保存结果。\n',encoding='utf-8')
zip_path=OUT/'ICP40家公司_JSON与机制_20261116.zip'
with zipfile.ZipFile(zip_path,'w',zipfile.ZIP_DEFLATED) as z:
 for f in OUT.iterdir():
  if f.is_file() and f.suffix in {'.json','.md'}:z.write(f,f.name)
assert len(load(OUT/'40家公司_字段证据与评分.json')['records'])==40
print(json.dumps(dict(records=40,graded=graded_count,failed=failed_count,cases=5,grades=counts,zip_bytes=zip_path.stat().st_size),ensure_ascii=False))
