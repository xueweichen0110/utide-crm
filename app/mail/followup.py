"""Follow-up schedule: derive due briefs from synced sends and replies.

Only live-synced outbound sends open follow-ups; backfilled history never
triggers an overdue reminder (matches the existing sync convention).
"""
from datetime import datetime, timezone

from psycopg.rows import dict_row

from app.db import get_connection

D4_DAYS = 4
D10_DAYS = 10
PAUSE_DAYS = 30

ACTIONS = {
    'd4_due': '确认送达，可附技术手册/资料',
    'd10_due': '发收尾跟进，明确下一步或告一段落',
}


def _company_names(conn):
    names = {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute('''
            SELECT DISTINCT ON (lower(b.mailbox), lower(i.input->>'email'))
                b.mailbox, i.input->>'email' AS email, i.input->>'company_name' AS company_name
            FROM mail_batch_items i JOIN mail_batches b ON b.id = i.batch_id
            WHERE i.input ? 'email' AND i.input->>'email' IS NOT NULL
            ORDER BY lower(b.mailbox), lower(i.input->>'email'), i.id DESC
        ''')
        for row in cur.fetchall():
            names[(row['mailbox'].lower(), (row['email'] or '').strip().lower())] = (row['company_name'] or '').strip()
    return names


def _stage_for(last_sent_at, replied, now):
    if replied:
        return 'closed'
    days = (now - last_sent_at).days
    if days >= PAUSE_DAYS:
        return 'paused'
    if days >= D10_DAYS:
        return 'd10_due'
    if days >= D4_DAYS:
        return 'd4_due'
    return 'sent'


def refresh_followups():
    now = datetime.now(timezone.utc)
    with get_connection() as conn:
        names = _company_names(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''
                SELECT s.actor_userid, s.mailbox, lower(r.email) AS recipient_email,
                       MAX(s.sent_at) AS last_sent_at,
                       (array_agg(s.message_id ORDER BY s.sent_at DESC))[1] AS last_outbound_message_id,
                       array_agg(DISTINCT s.message_id) FILTER (WHERE s.message_id IS NOT NULL) AS outbound_message_ids
                FROM customer_email_interactions s
                CROSS JOIN LATERAL unnest(s.recipient_emails) AS r(email)
                WHERE s.direction='outbound' AND s.event_kind='sent'
                  AND s.sent_at IS NOT NULL AND s.ingest_mode='live'
                GROUP BY s.actor_userid, s.mailbox, lower(r.email)
            ''')
            rows = cur.fetchall()
        for row in rows:
            replied = False
            last_reply_at = None
            if row['outbound_message_ids']:
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute('''
                        SELECT MAX(m.received_at) AS last_reply_at
                        FROM customer_email_interactions m
                        WHERE m.actor_userid=%s AND m.mailbox=%s AND m.direction='inbound'
                          AND LOWER(BTRIM(m.sender_email))=LOWER(BTRIM(%s))
                          AND m.received_at IS NOT NULL AND m.received_at >= %s
                          AND m.refs ?| %s
                          AND m.event_kind IN ('reply_unreviewed','human_reply')
                          AND COALESCE(m.raw_data->>'mail_classification','') NOT IN ('security_notice','promotion')
                    ''', (row['actor_userid'], row['mailbox'], row['recipient_email'],
                          row['last_sent_at'], row['outbound_message_ids']))
                    got = cur.fetchone()
                last_reply_at = got['last_reply_at'] if got else None
                replied = last_reply_at is not None
            stage = _stage_for(row['last_sent_at'], replied, now)
            company = names.get((row['mailbox'].lower(), row['recipient_email']), '')
            with conn.cursor() as cur:
                cur.execute('''
                    INSERT INTO mail_followups (actor_userid, mailbox, recipient_email, company_name,
                        last_sent_at, last_outbound_message_id, stage, last_reply_at, updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,NOW())
                    ON CONFLICT (actor_userid, mailbox, recipient_email) DO UPDATE SET
                        company_name=EXCLUDED.company_name,
                        last_sent_at=GREATEST(mail_followups.last_sent_at, EXCLUDED.last_sent_at),
                        last_outbound_message_id=COALESCE(EXCLUDED.last_outbound_message_id,
                            mail_followups.last_outbound_message_id),
                        last_reply_at=COALESCE(EXCLUDED.last_reply_at, mail_followups.last_reply_at),
                        stage=EXCLUDED.stage,
                        last_brief_at=CASE WHEN EXCLUDED.stage <> mail_followups.stage
                                           THEN NULL ELSE mail_followups.last_brief_at END,
                        updated_at=NOW()
                ''', (row['actor_userid'], row['mailbox'], row['recipient_email'], company,
                      row['last_sent_at'], row['last_outbound_message_id'], stage, last_reply_at))
    return now


def due_briefs():
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute('''
            SELECT * FROM mail_followups
            WHERE stage IN ('d4_due','d10_due') AND last_brief_at IS NULL
            ORDER BY actor_userid, last_sent_at
        ''')
        return [dict(r) for r in cur.fetchall()]


def mark_briefed(actor, mailbox, recipient_email):
    with get_connection() as conn:
        conn.execute(
            'UPDATE mail_followups SET last_brief_at=NOW(), updated_at=NOW() '
            'WHERE actor_userid=%s AND mailbox=%s AND recipient_email=%s',
            (actor, mailbox, recipient_email))


def list_followups(actor):
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute('''
            SELECT recipient_email, company_name, last_sent_at, stage,
                   last_outbound_message_id, last_reply_at, followed_up_at
            FROM mail_followups
            WHERE actor_userid=%s AND stage IN ('sent','d4_due','d10_due')
            ORDER BY last_sent_at DESC LIMIT 50
        ''', (actor,))
        return [dict(r) for r in cur.fetchall()]


def sales_brief(row):
    label = row['company_name'] or row['recipient_email']
    stage = row['stage']
    days = 'D+4' if stage == 'd4_due' else 'D+10'
    return (
        f"【跟进提醒 · {days}】{label}（{row['recipient_email']}）\n"
        f"上次发送：{row['last_sent_at'].strftime('%Y-%m-%d')}\n"
        f"建议动作：{ACTIONS.get(stage, '')}\n"
        f"回复「跟进 {label}」即可生成跟进草稿（草稿不自动发送，需你审核后手动发出）。"
    )


def admin_summary(briefs):
    if not briefs:
        return ''
    lines = [f'【外联跟进汇总】今日 {len(briefs)} 位到期：']
    for row in briefs:
        lines.append(f"- {row['actor_userid']} · {row['company_name'] or row['recipient_email']} "
                     f"（{'D+4' if row['stage']=='d4_due' else 'D+10'}）")
    return '\n'.join(lines)