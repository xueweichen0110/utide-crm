"""Bounded opt-in worker; separate from IMAP ingestion and webhook submission."""
import os
import hashlib
import json
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.db import get_connection
from app.access_control import load_principal
from app.mail.accounts import authorize_mail
from app.mail.reply_analysis import VERSION, fingerprint, interpret, validate

def run(actor, limit=10, model=interpret):
    if (os.getenv('UTIDE_MAIL_REPLY_ANALYSIS_ENABLED') != '1'
            or os.getenv('UTIDE_MAIL_SCREENING_ENABLED') != '1'):
        return {'state':'disabled'}
    from app.sales_preferences import preference_context
    principal = load_principal(actor)
    mailbox = authorize_mail(actor, 'read', principal)
    preferences = preference_context(principal)
    context_hash = hashlib.sha256(json.dumps({'model':os.getenv('UTIDE_MAIL_REPLY_ANALYSIS_MODEL'),
        'preferences':preferences}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    completed = failed = 0
    with get_connection() as conn:
        conn.autocommit = True
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT m.*,l.prospect_id FROM customer_email_interactions m
                JOIN mail_prospect_links l ON l.interaction_id=m.id AND l.state='linked' JOIN mail_prospects p ON p.id=l.prospect_id
                WHERE m.actor_userid=%s AND m.mailbox=%s AND m.direction='inbound'
                AND m.ingest_mode='live' AND m.event_kind IN ('reply_unreviewed','human_reply')
                AND COALESCE(m.raw_data->>'mail_classification','') <> 'security_notice'
                AND (p.created_by=%s OR p.owner_userid=%s)
                AND NOT EXISTS (SELECT 1 FROM mail_reply_analysis a WHERE a.interaction_id=m.id AND a.prompt_version=%s AND a.source_body_hash=md5(m.body_text) AND a.context_hash=%s)
                AND NOT EXISTS (SELECT 1 FROM mail_reply_analysis_attempts a WHERE a.interaction_id=m.id AND a.prompt_version=%s AND a.source_body_hash=md5(m.body_text) AND a.context_hash=%s AND (a.attempts>=3 OR a.retry_after>NOW()))
                AND COALESCE(m.raw_data->>'body_omitted','false')<>'true'
                AND m.body_text NOT LIKE '%%[正文超过%%' AND m.body_text NOT LIKE '[邮件超过%%'
                AND m.body_text IS NOT NULL AND m.body_text<>'' ORDER BY m.id DESC LIMIT %s''',
                (actor,mailbox,actor,actor,VERSION,context_hash,VERSION,context_hash,max(1,min(50,limit))))
            rows = cur.fetchall()
            for row in rows:
                from app.mail.business_screening import projection_gate
                if not projection_gate(cur, row, actor, mailbox):
                    continue
                body = row['body_text']
                digest = fingerprint(body, context_hash)
                body_hash = hashlib.md5(body.encode()).hexdigest()
                with conn.transaction():
                    cur.execute('SELECT pg_try_advisory_xact_lock(%s)', (row['id'],))
                    if not cur.fetchone()['pg_try_advisory_xact_lock']:
                        continue
                    cur.execute('SELECT 1 FROM mail_reply_analysis WHERE interaction_id=%s AND input_hash=%s', (row['id'],digest))
                    if cur.fetchone():
                        continue
                    cur.execute('''SELECT 1 FROM mail_reply_analysis_attempts
                        WHERE interaction_id=%s AND prompt_version=%s AND source_body_hash=%s
                          AND context_hash=%s AND (attempts>=3 OR retry_after>NOW())''',
                        (row['id'], VERSION, body_hash, context_hash))
                    if cur.fetchone():
                        continue
                    try:
                        raw = interpret(body, preferences) if model is interpret else model(body)
                        result = validate(raw, body)
                        result['_usage'] = raw.get('_usage', {})
                    except Exception as error:
                        cur.execute('''INSERT INTO mail_reply_analysis_attempts(interaction_id,prompt_version,source_body_hash,context_hash,attempts,retry_after,error_type) VALUES(%s,%s,%s,%s,1,NOW()+INTERVAL '5 minutes',%s) ON CONFLICT(interaction_id,prompt_version,source_body_hash,context_hash) DO UPDATE SET attempts=mail_reply_analysis_attempts.attempts+1,retry_after=NOW()+INTERVAL '5 minutes',error_type=EXCLUDED.error_type''', (row['id'],VERSION,body_hash,context_hash,type(error).__name__))
                        failed += 1
                        continue
                    assert authorize_mail(actor,'read',load_principal(actor)) == mailbox, 'mailbox changed'
                    cur.execute('''SELECT body_text,l.prospect_id FROM customer_email_interactions m
                        JOIN mail_prospect_links l ON l.interaction_id=m.id AND l.state='linked'
                        JOIN mail_prospects p ON p.id=l.prospect_id
                        WHERE m.id=%s AND m.actor_userid=%s AND m.mailbox=%s AND (p.created_by=%s OR p.owner_userid=%s) FOR UPDATE OF m,l,p''', (row['id'],actor,mailbox,actor,actor))
                    fresh = cur.fetchone()
                    if not fresh or fresh['body_text'] != body or fresh['prospect_id'] != row['prospect_id']:
                        continue
                    if not projection_gate(cur, row, actor, mailbox):
                        continue
                    cur.execute('''INSERT INTO mail_reply_analysis(interaction_id,input_hash,prompt_version,source_body_hash,context_hash,prospect_id,result)
                        VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING''',
                        (row['id'],digest,VERSION,body_hash,context_hash,row['prospect_id'],Jsonb(result)))
                    completed += 1
    return {'state':'completed','completed':completed,'failed':failed}

if __name__ == '__main__':
    import argparse,json
    parser=argparse.ArgumentParser()
    parser.add_argument('--actor', required=True)
    parser.add_argument('--limit',type=int,default=10)
    args=parser.parse_args()
    print(json.dumps(run(args.actor,args.limit)))
