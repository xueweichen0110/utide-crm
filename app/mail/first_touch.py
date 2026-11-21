"""First actual sent-mail evidence, scoped to the authorized mailbox and object."""
from zoneinfo import ZoneInfo


def format_first_touch(value):
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError('first touch timestamp must include timezone')
    return value.astimezone(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds')


def first_touch(cur, prospect_id, actor, mailbox):
    cur.execute('''SELECT MIN(m.sent_at) AS first_touch_at
        FROM customer_email_interactions m
        JOIN mail_prospect_links l ON l.interaction_id=m.id AND l.state='linked'
        WHERE l.prospect_id=%s AND m.actor_userid=%s AND m.mailbox=%s
          AND m.direction='outbound' AND m.event_kind='sent' AND m.sent_at IS NOT NULL
          AND COALESCE(m.raw_data->>'mail_classification','') NOT IN ('security_notice','promotion')''',
        (prospect_id, actor, mailbox))
    return format_first_touch(cur.fetchone()['first_touch_at'])


def first_touch_lead(cur, lead_id, actor, mailbox):
    if not lead_id:
        return None
    cur.execute('''SELECT * FROM customer_email_interactions
        WHERE lead_id=%s AND actor_userid=%s AND mailbox=%s
          AND direction='outbound' AND event_kind='sent' AND sent_at IS NOT NULL
          ORDER BY sent_at,id''',
        (lead_id,actor,mailbox))
    from app.mail.business_screening import projection_gate
    for row in cur.fetchall():
        if projection_gate(cur,row,actor,mailbox):
            return format_first_touch(row['sent_at'])
    return None
