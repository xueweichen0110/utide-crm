"""Bounded IMAP batches. Checkpoints and final mailbox text, not model drafts, are authoritative."""
import email
from email import policy
from email.utils import getaddresses, parsedate_to_datetime
import hashlib
from html.parser import HTMLParser
import re
from datetime import datetime, timezone

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.db import get_connection
from app.access_control import load_principal
from app.mail.accounts import authorize_mail, account_configs
from app.agent.outreach import header_kind
from app.mail.pilot import pilot_users, connect_mailbox, quote_folder
from app.mail.store import MailStore
from app.mail.sync_control import require_ready

MAX_BYTES = 2 * 1024 * 1024


class UIDValidityChanged(ValueError):
    """Stop instead of silently losing an interval or importing old messages."""


class PlainHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'): self.hidden += 1
        if tag in ('p', 'div', 'br'): self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script', 'style'): self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden: self.parts.append(data)


def clean_mid(value):
    value = str(value or '').strip().strip('<>')
    return value if value and len(value) <= 998 and not re.search(r'[\s<>]', value) else None


def parse_message(raw, fallback):
    m = email.message_from_bytes(raw, policy=policy.default)
    from app.mail.filtering import classify
    classification,filter_reason=classify(m)
    sender = next((a.lower() for _, a in getaddresses(m.get_all('From', []))), '')
    recipients = sorted({a.lower() for _, a in getaddresses(m.get_all('To', []) + m.get_all('Cc', [])) if a})
    to_emails = sorted({a.lower() for _,a in getaddresses(m.get_all('To', [])) if a})
    cc_emails = sorted({a.lower() for _,a in getaddresses(m.get_all('Cc', [])) if a})
    try:
        when = parsedate_to_datetime(str(m.get('Date', '')))
        if when.tzinfo is None: when = when.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, OverflowError):
        when = fallback
    part = m.get_body(preferencelist=('plain', 'html'))
    try:
        body = part.get_content() if part else ''
    except (LookupError, UnicodeError):
        body = (part.get_payload(decode=True) or b'').decode('utf-8', errors='replace') if part else ''
    if part and part.get_content_type() == 'text/html':
        parser = PlainHTML()
        parser.feed(str(body))
        body = ''.join(parser.parts)
    body = str(body)
    if len(body) > 40000: body = body[:40000] + '\n[正文超过试验展示限制，请到原邮箱查看完整内容]'
    refs = [clean_mid(x) for x in re.findall(r'<([^<>]+)>', ' '.join(str(x) for x in m.get_all('References', []) + m.get_all('In-Reply-To', [])))]
    mid = clean_mid(m.get('Message-ID'))
    # Copies with the same message ID and same content coalesce only for statistics.
    logical = hashlib.sha256(('\n'.join([mid or '', sender, ','.join(recipients), str(m.get('Subject','')), when.isoformat(), body])).encode()).hexdigest()
    result=dict(message_id=mid, logical_key=logical, sender=sender, recipients=recipients,
                to_emails=to_emails,cc_emails=cc_emails,
                subject=str(m.get('Subject', ''))[:1000], body=body, refs=[r for r in refs if r],
                occurred_at=when, event_kind=header_kind(m),classification=classification,filter_reason=filter_reason)
    if classification=='security_notice':result.update(subject='[已过滤账号安全通知]',body='',sender='',recipients=[],to_emails=[],cc_emails=[],message_id=None,refs=[],event_kind='security_notice')
    return result


def uidvalidity(box):
    _, values = box.response('UIDVALIDITY')
    if not values or not str(values[0].decode() if isinstance(values[0], bytes) else values[0]).isdigit():
        raise ValueError('服务器缺少稳定UIDVALIDITY，停止推进检查点。')
    return int(values[0])


def fetch_batch(box, folder, checkpoint, limit=100):
    """Returns parsed rows and new cursor; failures never skip an unpersisted UID."""
    if box.select(quote_folder(folder), readonly=True)[0] != 'OK':
        raise ValueError('无法打开配置目录，请核对服务器实际文件夹名称。')
    validity = uidvalidity(box)
    reset = checkpoint['uidvalidity'] not in (None, validity)
    if not checkpoint.get('backfill', True) and reset:
        raise UIDValidityChanged('邮箱UIDVALIDITY改变，请管理员核对恢复；未推进断点。')
    if not checkpoint.get('backfill', True) and checkpoint['uidvalidity'] is None:
        _, values = box.response('UIDNEXT')
        raw = values[0] if values else None
        raw = raw.decode() if isinstance(raw, bytes) else str(raw or '')
        if not raw.isdigit() or int(raw) < 1:
            raise ValueError('无法建立新增邮件起点，停止；不会自动读取历史。')
        return [],validity,int(raw)-1,True,reset
    last = 0 if reset else checkpoint['last_uid']
    terms = ['UID', f'{last + 1}:*']
    if checkpoint['since_date']:
        terms += ['SINCE', checkpoint['since_date'].strftime('%d-%b-%Y')]
    status, found = box.uid('SEARCH', None, *terms)
    if status != 'OK': raise ValueError('目录检索失败')
    numbers = sorted({int(u) for u in (found[0].split() if found and found[0] else []) if int(u) > last})
    rows = []
    for uid in numbers[:limit]:
        status, meta = box.uid('FETCH', str(uid), '(RFC822.SIZE INTERNALDATE)')
        if status != 'OK' or not meta or meta[0] is None:
            raise ValueError('邮件元数据获取失败，保留检查点')
        text = b' '.join(x if isinstance(x, bytes) else x[0] for x in meta if isinstance(x, (bytes, tuple)))
        size = re.search(rb'RFC822.SIZE (\d+)', text)
        if not size: raise ValueError('无法确认邮件大小')
        large = int(size[1]) > MAX_BYTES
        fields = '(BODY.PEEK[HEADER])' if large else '(BODY.PEEK[])'
        status, parts = box.uid('FETCH', str(uid), fields)
        raw = next((x[1] for x in parts if isinstance(x, tuple)), None) if status == 'OK' else None
        if raw is None: raise ValueError('邮件内容获取失败，保留检查点')
        date = re.search(rb'INTERNALDATE "([^"]+)"', text)
        fallback = datetime.strptime(date[1].decode(), '%d-%b-%Y %H:%M:%S %z') if date else datetime.now(timezone.utc)
        row = parse_message(raw, fallback)
        if large and row['classification']!='security_notice': row['body'] = '[邮件超过2MB，试验仅保存邮件头；请到原邮箱查看正文和附件]'
        rows.append({**row, 'uid': uid})
    return rows, validity, (rows[-1]['uid'] if rows else last), len(numbers) <= limit, reset


def persist_batch(conn, p, mailbox, checkpoint, rows, validity, last, complete, reset, store):
    direction = 'received' if checkpoint['folder'] == 'INBOX' else 'sent'
    mode = 'backfill' if checkpoint['backfill'] or reset else 'live'
    from app.mail.crm_projection import ProjectionRepository
    with conn.cursor(row_factory=dict_row) as cur:
        for row in rows:
            # Mail evidence does not create or update sales records.
            lead,customer,business_lead=None,None,None
            if direction == 'sent': row['event_kind'] = 'sent'
            cur.execute('''INSERT INTO customer_email_interactions
                (actor_userid,mailbox,folder,uidvalidity,uid,message_id,logical_key,direction,sender_email,recipient_emails,
                 subject,body_text,refs,received_at,sent_at,event_kind,ingest_mode,lead_id,customer_id,match_status,response_status,business_lead_id,raw_data)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT(actor_userid,mailbox,folder,uidvalidity,uid) DO NOTHING RETURNING id''',
                (p.userid,mailbox,checkpoint['folder'],validity,row['uid'],row['message_id'],row['logical_key'],
                 'inbound' if direction=='received' else 'outbound',
                 row['sender'],row['recipients'],row['subject'],row['body'],Jsonb(row['refs']),
                 row['occurred_at'] if direction=='received' else None,row['occurred_at'] if direction=='sent' else None,
                 row['event_kind'],mode,lead,customer,'unmatched',
                 'pending' if direction=='received' else None,business_lead,
                 Jsonb({'mail_classification':row.get('classification','needs_review'),'filter_reason':row.get('filter_reason','legacy'),
                        'address_headers_v1':{'to':row.get('to_emails',[]),'cc':row.get('cc_emails',[])},
                        'body_omitted':row.get('classification')=='security_notice'})))
            cur.fetchone()
        if direction == 'received':
            # A synced workbench row must be refreshed when its reply arrives.
            for row in rows:
                ProjectionRepository.invalidate(conn, p.userid, mailbox, row.get('refs'))
        cur.execute('''UPDATE mail_pilot_sync SET uidvalidity=%s,last_uid=%s,backfill=%s,
            requested=%s,synced_at=NOW(),last_error=NULL WHERE actor_userid=%s AND mailbox=%s AND folder=%s''',
            (validity,last,False if complete else checkpoint['backfill'] or reset,not complete,p.userid,mailbox,checkpoint['folder']))


def reconcile_threads(conn, p, mailbox, store):
    """Resolve bounded late-arriving sent evidence after independent folder backfills."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute('''SELECT m.* FROM mail_pilot_messages m WHERE m.actor_userid=%s AND m.mailbox=%s
            AND m.direction='received' AND m.match_status='unmatched' AND EXISTS
            (SELECT 1 FROM mail_pilot_messages s WHERE s.actor_userid=m.actor_userid AND s.mailbox=m.mailbox
             AND s.direction='sent' AND m.refs ? s.message_id AND (s.lead_id IS NOT NULL OR s.customer_id IS NOT NULL OR s.business_lead_id IS NOT NULL))
            ORDER BY m.id LIMIT 100''', (p.userid,mailbox))
        for row in cur.fetchall():
            kind,target = store.match_thread(conn,p,mailbox,row['refs'])
            if not kind:
                continue
            lead,customer = (target,None) if kind=='lead' else (None,target if kind=='customer' else None)
            business_lead=target if kind=='business_lead' else None
            cur.execute("""UPDATE customer_email_interactions SET lead_id=%s,customer_id=%s,business_lead_id=%s,match_status='matched',updated_at=NOW()
                        WHERE id=%s AND actor_userid=%s AND mailbox=%s""", (lead,customer,business_lead,row['id'],p.userid,mailbox))
            if lead and row['message_id'] and (('ai_crm','write_own') in p.permissions or p.all('ai_crm','write')):
                cur.execute('''INSERT INTO outreach_email_events(lead_id,mailbox,message_id,event_kind,occurred_at)
                    VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING''',
                    (lead,mailbox,row['message_id'],row['event_kind'],row['occurred_at']))
            if business_lead and row['message_id'] and (('crm','write_own') in p.permissions or p.all('crm','write')):
                cur.execute('''INSERT INTO outreach_email_events(business_lead_id,mailbox,message_id,event_kind,occurred_at)
                    VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING''',
                    (business_lead,mailbox,row['message_id'],row['event_kind'],row['occurred_at']))


def refresh_lead_states(conn, p, mailbox):
    """Own leads only; historical data never opens overdue followup tasks."""
    if not (('ai_crm', 'write_own') in p.permissions or p.all('ai_crm','write')):
        return
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SELECT id FROM lead_screening_results WHERE outreach_owner_userid=%s FOR UPDATE', (p.userid,))
        for lead in cur.fetchall():
            cur.execute('''SELECT DISTINCT ON(logical_key,direction) * FROM mail_pilot_messages
                WHERE actor_userid=%s AND mailbox=%s AND lead_id=%s ORDER BY logical_key,direction,id''', (p.userid,mailbox,lead['id']))
            messages = cur.fetchall()
            sent = sorted([m for m in messages if m['direction']=='sent'], key=lambda m:m['occurred_at'])
            if not sent: continue
            latest = sent[-1]
            # Only a reply to the latest outgoing thread cancels its reminder.
            thread = set(latest['refs']) | {latest['message_id']}
            incoming = [m for m in messages if m['direction']=='received' and m['occurred_at'] >= latest['occurred_at']
                        and thread.intersection(set(m['refs']))]
            latest_reply = max(incoming,key=lambda m:m['occurred_at']) if incoming else None
            reply_status = {'reply_unreviewed':'unreviewed','auto_reply':'auto_reply','failure_notice':'failure_notice'}.get(latest_reply['event_kind'] if latest_reply else '', 'awaiting')
            cur.execute('''UPDATE lead_screening_results SET email_send_count=GREATEST(email_send_count,%s),
                last_email_sent_at=GREATEST(last_email_sent_at,%s),contacted_at=COALESCE(contacted_at,%s),
                outbound_email_message_id=%s,email_last_checked_at=NOW(),
                email_delivery_status=CASE WHEN email_delivery_status IN ('bounced','delivered') THEN email_delivery_status ELSE 'sent_unconfirmed' END,
                email_reply_status=CASE WHEN email_reply_status IN ('human_reply','positive','negative') THEN email_reply_status ELSE %s END,
                next_followup_at=CASE WHEN do_not_contact OR email_reply_status IN ('human_reply','positive','negative') OR %s<>'awaiting' THEN NULL
                    WHEN %s='live' THEN %s + INTERVAL '96 hours' ELSE next_followup_at END,
                outreach_status=CASE WHEN outreach_status='replied' THEN outreach_status ELSE 'contacted' END,
                sync_status='pending',updated_at=NOW() WHERE id=%s AND outreach_owner_userid=%s
                AND (last_email_sent_at IS NULL OR last_email_sent_at<=%s)''',
                (len(sent),latest['occurred_at'],sent[0]['occurred_at'],latest['message_id'],reply_status,reply_status,
                 latest['ingest_mode'],latest['occurred_at'],lead['id'],p.userid,latest['occurred_at']))


def sync_user(actor, connector=connect_mailbox, principal_loader=load_principal, store=None):
    if actor not in pilot_users(): raise ValueError('不是试验账号')
    require_ready()
    store = store or MailStore()
    p = principal_loader(actor)
    mailbox = authorize_mail(actor, 'read', p)
    box = None
    # Session advisory lock: independent of commits; prevents concurrent scans for this mailbox.
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute('SELECT pg_try_advisory_lock(hashtext(%s))', ('mail-sync:' + mailbox,))
            if not cur.fetchone()[0]: return {'status':'busy'}
        conn.commit()
        try:
            with conn.cursor(row_factory=dict_row) as cur:
                for folder in ('INBOX',account_configs()[actor].get('sent_folder','Sent Messages')):
                    cur.execute('''INSERT INTO mail_pilot_sync(actor_userid,mailbox,folder,since_date,backfill,requested)
                        VALUES(%s,%s,%s,NULL,FALSE,FALSE) ON CONFLICT(actor_userid,mailbox,folder) DO NOTHING''',
                        (actor,mailbox,folder))
                cur.execute("SELECT * FROM mail_pilot_sync WHERE actor_userid=%s AND mailbox=%s ORDER BY (folder='INBOX'),folder", (actor,mailbox))
                checkpoints = cur.fetchall()
            if not checkpoints: return {'status':'not_requested'}
            box, _ = connector(actor)
            total = 0
            for cp in checkpoints:
                rows, validity, last, complete, reset = fetch_batch(box, cp['folder'], cp)
                fresh = principal_loader(actor)
                if authorize_mail(actor, 'read', fresh) != mailbox: raise ValueError('邮箱绑定已改变')
                persist_batch(conn,fresh,mailbox,cp,rows,validity,last,complete,reset,store)
                if rows:
                    from app.mail.followup_signal import signal_new_mail
                    signal_new_mail(conn)
                conn.commit()
                total += len(rows)
            fresh = principal_loader(actor)
            if authorize_mail(actor,'read',fresh) != mailbox: raise ValueError('邮箱绑定已改变')
            # Business matching and follow-up transitions require explicit separate actions.
            return {'status':'ok','processed':total}
        except Exception as error:
            conn.rollback()
            with conn.cursor() as cur:
                cur.execute('UPDATE mail_pilot_sync SET last_error=%s WHERE actor_userid=%s AND mailbox=%s',
                            ('同步失败，请核对授权、目录和数据库；未越过失败批次。',actor,mailbox))
            conn.commit()
            diag=getattr(error,'diag',None)
            return {'status':'error','error_type':type(error).__name__,
                    'sqlstate':getattr(error,'sqlstate',None),
                    'constraint':getattr(diag,'constraint_name',None)}
        finally:
            if box:
                try: box.logout()
                except Exception: pass
            with conn.cursor() as cur:
                cur.execute('SELECT pg_advisory_unlock(hashtext(%s))', ('mail-sync:' + mailbox,))
            conn.commit()
