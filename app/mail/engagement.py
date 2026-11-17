"""Owner-scoped outreach evidence; non-auto receipt is not confirmed human intent."""
from datetime import timedelta,datetime,timezone
from psycopg.rows import dict_row
from app.db import get_connection
from app.mail.addresses import metadata,outbound_recipients

EXCLUDED={'security_notice','promotion'}
def business(row):
    return not excluded(row) and (
        metadata(row).get('mail_classification')=='business'
        or bool(row.get('prospect_id'))
        or any(row.get(key) for key in ('lead_id','business_lead_id','customer_id')))

def excluded(row):return metadata(row).get('mail_classification') in EXCLUDED or (metadata(row).get('sales_intake') or {}).get('state')=='excluded'
def identity(row):return (row.get('actor_userid'),row['mailbox'],row.get('logical_key') or row.get('message_id') or 'uid:'+str(row['id']),row['direction'])

def evidence(rows):
    """Shared evidence sets so reports cannot diverge from summarize()."""
    unique={identity(row):row for row in rows if not excluded(row)}
    outgoing=[r for r in unique.values() if r['direction']=='outbound' and r.get('event_kind')=='sent' and business(r)]
    contacts=set();by_mid={};unverified=0
    for row in outgoing:
        addresses,verified=outbound_recipients(row)
        if not verified:unverified+=1
        for address in addresses:
            contact=(row.get('actor_userid'),row['mailbox'],address.casefold());contacts.add(contact)
            if row.get('message_id'):by_mid.setdefault((row.get('actor_userid'),row['mailbox'],row['message_id']),set()).add(contact)
    replied=set();confirmed=set();automatic=set();failure=set();bounced=set()
    human_rows=[];auto_rows=[];failure_rows=[]
    for row in unique.values():
        if row['direction']!='inbound':continue
        linked=set()
        for ref in row.get('refs') or []:linked.update(by_mid.get((row.get('actor_userid'),row['mailbox'],ref),set()))
        kind=row.get('event_kind')
        if kind=='failure_notice':
            if linked:
                failure.update(linked);failure_rows.append(row)
            if metadata(row).get('delivery_status')=='hard_bounce':bounced.update(linked)
            continue
        linked={c for c in linked if c[2]==(row.get('sender_email') or '').casefold()}
        if kind=='auto_reply':
            if linked:
                automatic.update(linked);auto_rows.append(row)
            continue
        if kind not in ('reply_unreviewed','human_reply') or not linked:continue
        replied.update(linked);human_rows.append(row)
        if row.get('response_status') in ('human_reply','positive','negative'):confirmed.update(linked)
    return {'rows':list(unique.values()),'outgoing':outgoing,'contacts':contacts,
            'unverified':unverified,'replied':replied,'confirmed':confirmed,
            'automatic':automatic,'failure':failure,'bounced':bounced,
            'human_rows':human_rows,'auto_rows':auto_rows,'failure_rows':failure_rows}


def summarize(rows):
    result=evidence(rows)
    outgoing=result['outgoing'];contacts=result['contacts'];unverified=result['unverified']
    replied=result['replied'];confirmed=result['confirmed'];automatic=result['automatic']
    failure=result['failure'];bounced=result['bounced']
    n=len(contacts);net=len(contacts-bounced)
    return {'sent_messages':len(outgoing),'sent_contacts':n,'non_auto_replied_contacts':len(replied),
        'confirmed_human_replied_contacts':len(confirmed),'auto_reply_contacts':len(automatic),
        'failure_notice_contacts':len(failure),'confirmed_hard_bounce_contacts':len(bounced),
        'non_auto_reply_rate':len(replied)/n if n else None,'confirmed_human_reply_rate':len(confirmed)/n if n else None,
        'net_non_auto_reply_rate':len(replied-bounced)/net if net else None,
        'untraceable_sent_messages':sum(not r.get('message_id') for r in outgoing),
        'unverified_address_roles':unverified,
        'note':'分母为窗口内实际发送的去重业务联系人，已排除抄送与本人地址；历史缺少To/Cc证据时按旧合集统计并计入未验证。'
               '草稿/SMTP接受不代表送达；非自动回复仍待业务审核，净分母只扣确认硬退信。'}

def own_stats(principal,mailbox,days=30):
    if not 1<=days<=365:raise ValueError('统计窗口须为1至365天')
    since=datetime.now(timezone.utc)-timedelta(days=days)
    with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
        cur.execute('''SELECT cei.*,l.prospect_id FROM customer_email_interactions cei
            LEFT JOIN mail_prospect_links l ON l.interaction_id=cei.id AND l.state='linked'
            WHERE cei.actor_userid=%s AND cei.mailbox=%s
            AND COALESCE(cei.sent_at,cei.received_at,cei.created_at)>=%s ORDER BY cei.id LIMIT 10001''',
            (principal.userid,mailbox,since))
        rows=[dict(row) for row in cur.fetchall()]
        if len(rows)>10000:raise ValueError('记录过多，请缩小窗口；不使用不完整数据算回复率')
        cur.execute('SELECT state,COUNT(*) FROM mail_send_actions WHERE actor_userid=%s AND mailbox=%s AND created_at>=%s GROUP BY state',(principal.userid,mailbox,since))
        states={row['state']:row['count'] for row in cur.fetchall()}
    return {'type':'result','state':'outreach_stats','days':days,'data':summarize(rows),'smtp_action_counts':states,
        'message':'本人业务邮件统计；待核回复、自动回复和退信分开。SMTP接受数单列，不与发件箱事实混算。'}
