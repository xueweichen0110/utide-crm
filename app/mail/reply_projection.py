"""Display reply suggestions without replacing scoring identities or mail bodies."""
import os


def append_reply_advice(cur, cells, kind, identifier, actor, extra, limit=4000):
    if (os.getenv('UTIDE_MAIL_REPLY_ANALYSIS_ENABLED') != '1'
            or os.getenv('UTIDE_MAIL_SCREENING_ENABLED') != '1'
            or 'development_advice' not in extra):
        return
    cur.execute("SELECT to_regclass('mail_reply_analysis') AS name")
    if not cur.fetchone()['name']:
        raise ValueError('reply analysis migration missing')
    column = 'a.prospect_id' if kind == 'prospect' else 'a.interaction_id'
    cur.execute(f'''SELECT a.result,a.state,a.input_hash,a.interaction_id,
            m.id,m.actor_userid,m.mailbox
        FROM mail_reply_analysis a JOIN customer_email_interactions m ON m.id=a.interaction_id
        JOIN mail_prospect_links l ON l.interaction_id=m.id AND l.prospect_id=a.prospect_id
        JOIN mail_prospects p ON p.id=a.prospect_id
        WHERE {column}=%s AND m.actor_userid=%s AND l.state='linked'
          AND (p.created_by=%s OR p.owner_userid=%s) AND a.state IN ('candidate','adopted')
          AND a.source_body_hash=md5(m.body_text)
        ORDER BY COALESCE(m.received_at,m.created_at) DESC,a.created_at DESC LIMIT 1''',
        (identifier, actor, actor, actor))
    row = cur.fetchone()
    if not row:
        return
    from app.mail.business_screening import projection_gate
    if not projection_gate(cur, row, actor, row['mailbox']):
        return
    result = row['result']
    state = '\u5df2\u91c7\u7528' if row['state'] == 'adopted' else '\u5019\u9009\uff0c\u5f85\u4eba\u5de5\u6838\u5bf9'
    version = f"RA-{row['interaction_id']}-{row['input_hash'][:12]}"
    text = (f"\u56de\u4fe1\u89e3\u8bfb\uff08{state}\uff1b{version}\uff09\n"
            + result['summary'] + '\n\u4e0b\u4e00\u6b65\uff1a' + result['next_action'])
    if cells.get('development_advice'):
        text = cells['development_advice'] + '\n\n' + text
    if len(text) > limit:
        raise ValueError('development advice exceeds configured limit')
    cells['development_advice'] = text
