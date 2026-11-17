"""Offline policy replay, not a fresh model evaluation and not refunded spend."""
import json,csv
from pathlib import Path
from collections import Counter
from entity_verification_policy import needs_identity_fallback

SOURCE=Path(__file__).resolve().parents[1]/'artifacts/entity-page-verification-local-proxy-30'
OUT=SOURCE/'optional-fields-policy-replay'
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    previous=json.loads((SOURCE/'business-fields-evaluation/results.json').read_text(encoding='utf-8'))
    inputs=json.loads((SOURCE/'entity-inputs.json').read_text(encoding='utf-8'))
    old=json.loads((SOURCE/'entity-results.json').read_text(encoding='utf-8'))
    chosen={k:(v['final'] if needs_identity_fallback(v['first']) else v['first']) for k,v in previous.items()}
    actual=sum(c['usage']['total_tokens'] for v in previous.values() for c in v['calls'])
    replay=sum(v['first']['usage']['total_tokens']+sum(c['usage']['total_tokens'] for c in v['calls'][1:])*(1 if needs_identity_fallback(v['first']) else 0) for v in previous.values())
    stats={'mode':'offline_policy_replay_not_new_model_run','records':30,'evaluated':len(chosen),'unchanged_identity_status':sum(chosen[k]['judgement']['status']==v['final']['judgement']['status'] for k,v in previous.items()),'historical_actual_tokens':actual,'replay_retained_call_tokens':replay,'avoidable_historical_call_tokens':actual-replay,'new_model_calls':0,'state_basis':dict(Counter(v['judgement'].get('state_basis','未知') for v in chosen.values()))}
    with (OUT/'company-backfill-review.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['编号','原公司名称','候选官网','核实状态','法定名称（可空）','法定名说明','地址原文','地址性质','其他地址','电话原文','城市','州','国家','州判定性质','州依据','证据编号','疑点','待补字段','程序处理','人工核对'])
        for k,inp in inputs.items():
            v=chosen.get(k,old[k]);j=v['judgement']
            missing=[name for field,name in [('legal_name','法定名称'),('address','地址'),('phone','电话'),('state','州')] if not j.get(field)]
            w.writerow([k,inp['company_name'],inp['candidate'],j['status'],j.get('legal_name',''),'官网自述，未核对官方登记' if j.get('legal_name') else '未核实，非必填',j.get('address',''),j.get('address_role',''),json.dumps(j.get('additional_addresses',[]),ensure_ascii=False),j.get('phone',''),j.get('city',''),j.get('state',''),j.get('country',''),j.get('state_basis','未知'),j.get('state_reason',''),' / '.join(j.get('evidence_ids',[])),j.get('ambiguity',''),' / '.join(missing),' / '.join(v.get('validation_flags',[])),''])
    (OUT/'summary.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf-8')
    (OUT/'report.md').write_text('# 法定名可空与主体补查策略回放\n\n'+json.dumps(stats,ensure_ascii=False,indent=2)+'\n\n保留地址、电话、法定主体名及城市/州/国家。法定名缺失不阻止初筛；字段未通过原文校验留空待补，不因附带字段触发主体全量补查。只有主体不确定、核心证据编号错误或调用错误才需要进一步处理。\n\n本次复用已完成的模型结果，未新增模型调用。98588为回放策略保留调用的用量，不是重新测试实耗；118027为上一轮实际消耗，不能返还。15条主体状态不变不代表全部字段内容相同或准确率已验证。无正文的其他15条仍未完成核实。新提示词/新策略已准备，但尚未重新调用验证其遵循效果。CSV仅为人工核对副本，不回填CRM。',encoding='utf-8')
    print(json.dumps(stats,ensure_ascii=True))
if __name__=='__main__':main()
