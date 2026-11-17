"""Header-only outreach evidence, replay-safe counts and conservative statuses."""
from datetime import datetime, timezone
from email.utils import getaddresses, parsedate_to_datetime
import re

from psycopg.rows import dict_row


def message_id(value):
    return (value or '').strip().strip('<>')  # Message-ID local part is case-sensitive.


def header_kind(message):
    content_type = message.get_content_type()
    if content_type == 'multipart/report' and message.get_param('report-type') == 'delivery-status':
        return 'failure_notice'  # Headers alone cannot distinguish hard/soft/delayed DSNs.
    if message.get('Auto-Submitted', 'no').lower() != 'no' or message.get('X-Autoreply') or message.get('X-Autorespond'):
        return 'auto_reply'
    return 'reply_unreviewed'  # Human/positive/negative requires review, not a guess.


def occurred_at(message):
    try:
        value = parsedate_to_datetime(message.get('Date', ''))
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
    except (TypeError, ValueError, OverflowError):
        return None


def record_headers(conn, mailbox_name, leads, sent_messages, inbox_messages):
    """Caller commits; advisory transaction lock serializes concurrent monitors."""
    counts = {'sent_matches': 0, 'reply_matches': 0, 'auto_reply_matches': 0, 'failure_matches': 0}
    touched = set()
    by_email = {}
    for lead in leads:
        by_email.setdefault(lead['contact_email'].strip().lower(), []).append(lead['id'])
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ('utide-outreach-monitor',))

        def record(lead_id, message, kind):
            mid, when = message_id(message.get('Message-ID')), occurred_at(message)
            if not mid or not when:
                return
            cur.execute('''INSERT INTO outreach_email_events
                (lead_id, mailbox, message_id, event_kind, occurred_at)
                VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING''',
                (lead_id, mailbox_name.lower(), mid, kind, when))
            if cur.rowcount:
                touched.add(lead_id)
                key = {'sent': 'sent_matches', 'reply_unreviewed': 'reply_matches',
                       'auto_reply': 'auto_reply_matches', 'failure_notice': 'failure_matches'}[kind]
                counts[key] += 1

        for msg in sent_messages:
            for _, address in getaddresses(msg.get_all('To', [])):
                matches = by_email.get(address.strip().lower(), [])
                if len(matches) == 1:  # Ambiguous shared addresses are not guessed.
                    record(matches[0], msg, 'sent')
        cur.execute('''SELECT message_id, lead_id FROM outreach_email_events
                       WHERE mailbox = %s AND event_kind = 'sent' ''', (mailbox_name.lower(),))
        outbound = {}
        for mid, lead_id in cur.fetchall():
            outbound.setdefault(mid, set()).add(lead_id)
        for msg in inbox_messages:
            refs = set(re.findall(r'<([^<>]+)>', ' '.join(
                msg.get_all('References', []) + msg.get_all('In-Reply-To', []))))
            matched = set().union(*(outbound.get(ref, set()) for ref in refs)) if refs else set()
            if len(matched) == 1:
                record(next(iter(matched)), msg, header_kind(msg))

    for lead_id in touched:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT * FROM outreach_email_events WHERE lead_id = %s
                           ORDER BY occurred_at, id''', (lead_id,))
            events = cur.fetchall()
            sent = [e for e in events if e['event_kind'] == 'sent']
            incoming = [e for e in events if e['event_kind'] != 'sent']
            if not sent:
                continue
            latest = incoming[-1] if incoming else None
            status = {'auto_reply': 'auto_reply', 'failure_notice': 'failure_notice',
                      'reply_unreviewed': 'unreviewed'}.get(latest['event_kind'] if latest else '', 'awaiting')
            action = {'auto_reply': '复核自动回复，暂不计入人工回复率',
                      'failure_notice': '复核投递通知；确认退信后更换联系方式',
                      'unreviewed': '人工确认是否真人回复及回复情绪',
                      'awaiting': '等待96小时后人工决定是否跟进'}[status]
            if len(sent) > 1 and status == 'awaiting':
                action = '已多次发送，请复核历史，勿自动重发'
            cur.execute('''UPDATE lead_screening_results SET
                email_send_count = %s, last_email_sent_at = %s,
                outbound_email_message_id = %s,
                contacted_at = COALESCE(contacted_at, %s),
                email_delivery_status = CASE WHEN email_delivery_status IN ('bounced','delivered')
                    THEN email_delivery_status ELSE 'sent_unconfirmed' END,
                email_reply_status = CASE WHEN email_reply_status IN ('human_reply','positive','negative')
                    THEN email_reply_status ELSE %s END,
                next_action = CASE WHEN do_not_contact THEN '已禁止触达'
                    WHEN email_reply_status IN ('human_reply','positive','negative') THEN next_action ELSE %s END,
                next_followup_at = CASE WHEN do_not_contact OR %s <> 'awaiting'
                    OR email_reply_status IN ('human_reply','positive','negative') THEN NULL
                    ELSE GREATEST(next_followup_at, %s + INTERVAL '96 hours') END,
                outreach_status = CASE WHEN outreach_status = 'replied' THEN outreach_status ELSE 'contacted' END,
                outreach_channel = 'email', email_last_checked_at = NOW(),
                sync_status = 'pending', updated_at = NOW()
                WHERE id = %s''', (len(sent), sent[-1]['occurred_at'], sent[-1]['message_id'],
                sent[0]['occurred_at'], status, action, status, sent[-1]['occurred_at'], lead_id))
    counts['changed_leads'] = len(touched)
    return counts


def summary(conn):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute('''WITH accounts AS (
            SELECT COALESCE(NULLIF(REGEXP_REPLACE(LOWER(BTRIM(company_name)),
                '[^[:alnum:]]+', '', 'g'), ''), 'row-' || id) AS account_key,
                SUM(email_send_count) AS attempts,
                BOOL_OR(email_send_count > 0) AS sent,
                BOOL_OR(email_delivery_status = 'bounced') AS bounced,
                BOOL_OR(email_reply_status IN ('human_reply','positive','negative')) AS replied,
                BOOL_OR(email_reply_status IN ('human_reply','positive','negative')
                    AND qualified_response IS TRUE) AS qualified,
                BOOL_OR(email_reply_status = 'auto_reply') AS auto_reply,
                BOOL_OR(email_reply_status IN ('unreviewed','failure_notice')) AS needs_review,
                BOOL_OR(next_followup_at <= NOW() AND NOT do_not_contact
                    AND email_reply_status = 'awaiting') AS due
            FROM lead_screening_results GROUP BY account_key)
            SELECT COUNT(*) AS accounts, COALESCE(SUM(attempts),0) AS attempts,
                COUNT(*) FILTER (WHERE sent) AS sent,
                COUNT(*) FILTER (WHERE sent AND NOT bounced) AS sent_without_known_bounce,
                COUNT(*) FILTER (WHERE bounced) AS bounced,
                COUNT(*) FILTER (WHERE sent AND NOT bounced AND replied) AS replied,
                COUNT(*) FILTER (WHERE sent AND NOT bounced AND qualified) AS qualified,
                COUNT(*) FILTER (WHERE auto_reply) AS auto_reply,
                COUNT(*) FILTER (WHERE needs_review) AS needs_review,
                COUNT(*) FILTER (WHERE due) AS due FROM accounts''')
        # PostgreSQL SUM(bigint) returns NUMERIC/Decimal. These are counts,
        # so normalize at the boundary before scheduler JSON serialization.
        data = {key: int(value) for key, value in dict(cur.fetchone()).items()}
    denom = data['sent_without_known_bounce']
    data['reply_rate'] = round(100 * data['replied'] / denom, 1) if denom else None
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute('''SELECT COALESCE(NULLIF(BTRIM(outreach_owner_userid), ''), '未分配') AS salesperson_userid,
            COUNT(*) FILTER (WHERE email_send_count > 0) AS sent,
            COUNT(*) FILTER (WHERE email_send_count > 0
                AND email_delivery_status <> 'bounced') AS sent_without_known_bounce,
            COUNT(*) FILTER (WHERE email_send_count > 0
                AND email_reply_status IN ('human_reply','positive','negative')) AS replied,
            SUM(email_send_count) AS attempts
            FROM lead_screening_results
            GROUP BY 1 ORDER BY sent_without_known_bounce DESC, salesperson_userid''')
        per_salesperson = []
        for row in cur.fetchall():
            base = row['sent_without_known_bounce']
            per_salesperson.append({
                'salesperson_userid': row['salesperson_userid'],
                'sent': row['sent'],
                'sent_without_known_bounce': base,
                'attempts': int(row['attempts'] or 0),
                'replied': row['replied'],
                'reply_rate': round(100 * row['replied'] / base, 1) if base else None,
            })
    data['per_salesperson'] = per_salesperson
    return data
