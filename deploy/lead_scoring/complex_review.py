"""Route supported ambiguities to high thinking; missing facts need research instead."""
def plan_review(raw,documents,decision):
    fields=set();texts={d['id']:d.get('text','') for d in documents}
    def refs(field):
        f=raw.get(field,{})
        return [r for r in f.get('evidence',[]) if isinstance(r,dict) and isinstance(r.get('quote'),str) and r['quote'] and r['quote'] in texts.get(r.get('doc_id'),'')]
    for field in ('identity','industry','business_model','procurement_adverse'):
        if raw.get(field,{}).get('state')=='矛盾' and len(refs(field))>=2:fields.add(field)
    for task in decision.get('review_tasks',[]):
        field=task.get('field')
        if task.get('type')=='channel_scope_review' and refs('channel_operations'):fields.add('channel_operations')
        if task.get('type') in {'business_arbitration','field_review'} and field=='procurement_adverse' and refs(field):fields.add(field)
    if decision.get('subgrade')=='B3' and refs('procurement_adverse'):fields.add('procurement_adverse')
    for context in decision.get('context_fields',[]):
        if context.get('citation_valid') and context.get('category') in {'entity_conflict','project_conflict','procurement_conflict'}:
            fields.add({'entity_conflict':'identity','project_conflict':'project_stage','procurement_conflict':'procurement_adverse'}[context['category']])
    return dict(action='high_thinking_review' if fields else 'supplement_evidence' if decision.get('subgrade')=='B2' else 'none',
                fields=sorted(fields),reasoning_effort='high' if fields else None,max_model_calls=1 if fields else 0,
                output_limit=24000 if fields else 0,may_assign_grade=False,may_overwrite_original=False,
                status='queued_not_executed' if fields else 'not_required',
                instruction='只核对列出的主体/项目/采购范围及原文，输出字段修正建议和证据；不足继续未知，不投票，不直接评级')
