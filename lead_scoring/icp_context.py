"""R2 context-field policy; preserve R1 grading mapping and evidence snapshots."""
import json
from pathlib import Path
from .icp import grade,CONFIG
POLICY=json.loads(Path(__file__).with_name('icp_context_rules.json').read_text(encoding='utf-8'))
VERSION=POLICY['version']
KNOWN=set(POLICY['routine_categories'])
CRITICAL=set(POLICY['arbitration_categories'])

def evaluate(raw,documents,contexts):
    decision=grade(raw,documents)
    texts={d['id']:d['text'] for d in documents};records=[];tasks=[]
    signals=raw.get('uncovered_signals',[])
    for i,signal in enumerate(signals):
        candidates=[c for c in contexts if type(c.get('signal_index')) is int and c['signal_index']==i]
        context=candidates[0] if len(candidates)==1 else {}
        refs=signal.get('evidence',[])
        valid=bool(refs) and all(isinstance(r,dict) and isinstance(r.get('quote'),str) and bool(r['quote']) and r['quote'] in texts.get(r.get('doc_id'),'') for r in refs)
        category=context.get('category','novel')
        if category not in KNOWN|CRITICAL:category='novel'
        if not valid:
            tasks.append(dict(type='evidence_repair',signal_index=i,reason='引用未通过原文校验，先核对来源正文；修复后再判断原信号'))
        elif category in CRITICAL:
            tasks.append(dict(type='entity_verification' if category=='entity_conflict' else 'business_arbitration',signal_index=i,reason=context.get('reason','分类需复核')))
        records.append(dict(signal_index=i,summary=signal.get('signal',''),category=category,
            reason=context.get('reason','未获有效唯一分类，保留待核实'),evidence=refs,citation_valid=valid,
            needs_arbitration=category in CRITICAL or not valid))
    conflicts=any(v=='矛盾' for v in decision['validated_states'].values())
    channel_conflicts=[k for k,v in decision.get('channel_states',{}).items() if v=='矛盾']
    for field in channel_conflicts:
        tasks.append(dict(type='business_arbitration',field=field,reason='渠道事实有矛盾，核实主体及时间范围；不凭矛盾触发C'))
    for field in decision['invalid_fields']:
        tasks.append(dict(type='evidence_repair',field=field,reason='字段状态或引文无效，保留未知并核验原文'))
    if decision.get('quality_review_required'):
        tasks.append(dict(type='quality_review',field='quality_risk',reason='核实风险事件主体、时间、涉及产品及整改状态；不改变ICP等级'))
    if decision['validated_states']['identity'] in {'未知','矛盾'}:
        tasks.append(dict(type='entity_verification',field='identity',reason='主体未确认，先核实名称与官网及主体关系'))
    if conflicts or decision['subgrade']=='B3':
        tasks.append(dict(type='business_arbitration',field='core_fields',reason='核心事实矛盾或采购路径不利，保留复核'))
    decision.update(rule_version=VERSION,grading_rule_version=CONFIG['version'],context_rule_version=VERSION,needs_arbitration=conflicts or bool(channel_conflicts) or decision['subgrade']=='B3' or decision.get('quality_review_required',False) or any(c['needs_arbitration'] for c in records),
                    context_fields=records,review_tasks=tasks,automatic_contact=False)
    return decision
