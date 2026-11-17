"""Reusable read-only cohort statistics over caller-authorized mail evidence.

Assignments must come from authoritative import/send records, never model guesses.
No DB, CRM, scheduling or sending dependency.
"""
from datetime import timedelta
from app.mail.engagement import summarize,excluded,business


def experiment_report(rows, assignments, *, actor, mailbox, start, end, as_of, observation_days=14):
    if any(t.tzinfo is None or t.utcoffset() is None for t in (start,end,as_of)):
        raise ValueError('实验时间必须带时区')
    if not start<end or as_of<start or type(observation_days) is not int or not 1<=observation_days<=365:
        raise ValueError('实验窗口或观察天数无效')
    own=[r for r in rows if r.get('actor_userid')==actor and r.get('mailbox')==mailbox]
    cohorts={};unassigned=[];ineligible=[]
    for row in own:
        if row.get('direction')!='outbound' or row.get('event_kind')!='sent':continue
        when=row.get('sent_at')
        if when is None or when.tzinfo is None:raise ValueError('实际发件时间缺失或无时区')
        if not start<=when<end or when>as_of:continue
        if excluded(row) or not business(row):ineligible.append(row['id']);continue
        assignment=assignments.get(row['id'])
        if not assignment or not all(isinstance(assignment.get(k),str) and assignment[k].strip() for k in ('source_id','batch_id')):
            unassigned.append(row['id']);continue
        cohorts.setdefault((assignment['source_id'],assignment['batch_id']),[]).append(row)
    result=[];rejected=set()
    for (source,batch),sent in sorted(cohorts.items()):
        sends={r['message_id']:r for r in sent if r.get('message_id')}
        first=min(r['sent_at'] for r in sent);last=max(r['sent_at'] for r in sent)
        deadline=last+timedelta(days=observation_days)
        replies=[]
        for row in own:
            when=row.get('received_at')
            if row.get('direction')!='inbound' or when is None or when.tzinfo is None:continue
            if not first<=when<=min(as_of,deadline):continue
            matched=[sends[ref] for ref in (row.get('refs') or []) if ref in sends]
            # A reply cannot precede the specific outgoing message it references.
            matched=[out for out in matched if out['sent_at']<=when]
            if not matched:
                if any(ref in sends for ref in (row.get('refs') or [])):rejected.add(row['id'])
                continue
            replies.append(row)
        versions=sorted({str(assignments.get(r['id'],{}).get('score_version')) for r in sent
                         if assignments.get(r['id'],{}).get('score_version')})
        result.append({'source_id':source,'batch_id':batch,'observation_deadline':deadline.isoformat(),
            'observation_complete':as_of>=deadline,'score_versions':versions,
            'metrics':summarize(sent+replies)})
    return {'cohorts':result,'unassigned_mail_ids':unassigned,'ineligible_mail_ids':ineligible,
            'replies_before_send_rejected':len(rejected),
            'cohort_start':start.isoformat(),'cohort_end_exclusive':end.isoformat(),'as_of':as_of.isoformat(),
            'note':'按联系人统计，分组不可直接相加；无回复不证明来源无效，不估算ROI。观察期按批次最后发件起算；'
                   '回复须晚于其引用的具体发件。'}
