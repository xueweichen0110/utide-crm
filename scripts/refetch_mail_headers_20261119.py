"""Refetch one stored mail's headers from its own mailbox. Read-only by default.

Searches only the given Message-ID in the actor's sent folder, prints To/Cc
and reply headers, and never prints the body. --apply fills recipient_emails,
sender_email and raw_data.address_headers_v1 only when they are still empty.
Never copies addresses from a different mail row.
"""
import argparse
import email
import json
import re
from email import policy
from email.utils import getaddresses

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.db import get_connection
from app.mail.accounts import authorize_mail, account_configs
from app.mail.pilot import connect_mailbox, quote_folder


def clean_mid(value):
    text = str(value or '').strip().strip('<>')
    return text if text and len(text) <= 998 and not re.search(r'[\s<>]', text) else None


def parse_headers(raw):
    message = email.message_from_bytes(raw, policy=policy.default)
    def addresses(name):
        return sorted({address.strip().lower()
                       for _, address in getaddresses(message.get_all(name, []))
                       if address and address.strip()})
    refs = [clean_mid(item) for item in
            re.findall(r'<([^<>]+)>', ' '.join(
                str(x) for x in message.get_all('References', []) + message.get_all('In-Reply-To', [])))]
    return {'from': addresses('From'), 'to': addresses('To'), 'cc': addresses('Cc'),
            'message_id': clean_mid(message.get('Message-ID')),
            'refs': list(dict.fromkeys(item for item in refs if item)),
            'subject_length': len(str(message.get('Subject', '')))}


def search_uid(box, message_id):
    for query in (message_id, '<' + message_id + '>'):
        status, data = box.uid('SEARCH', None, 'HEADER', 'Message-ID', query)
        if status != 'OK' or not data or not data[0]:
            continue
        uids = data[0].split()
        if len(uids) == 1:
            return uids[0]
        if len(uids) > 1:
            raise ValueError('同一 Message-ID 命中多封，停止以免取错邮件')
    return None


def fetch(box, uid):
    status, data = box.uid('FETCH', uid, '(RFC822)')
    if status != 'OK':
        raise ValueError('读取邮件失败')
    for part in data:
        if isinstance(part, tuple) and part[1]:
            return part[1]
    raise ValueError('邮件正文为空或已删除')


def load_row(cur, identifier, actor):
    cur.execute('''SELECT id,actor_userid,mailbox,message_id,recipient_emails,
        sender_email,raw_data FROM customer_email_interactions
        WHERE id=%s AND actor_userid=%s''', (identifier, actor))
    row = cur.fetchone()
    return dict(row) if row else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--actor', required=True)
    parser.add_argument('--id', type=int, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()

    report = {'read_only': not args.apply, 'model_calls': 0, 'writes': 0}
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            row = load_row(cur, args.id, args.actor)
            if not row:
                print(json.dumps({'error': '指定行不存在或不属于该用户'}, ensure_ascii=False, indent=2))
                return 1
            if not row['message_id']:
                print(json.dumps({'error': '该行没有 Message-ID，无法定位原邮件'}, ensure_ascii=False, indent=2))
                return 1
            mailbox = authorize_mail(args.actor, 'read')
            folder = account_configs()[args.actor].get('sent_folder', 'Sent Messages')
            report.update({'id': row['id'], 'mailbox': mailbox, 'folder': folder,
                           'current': {'recipient_emails': row['recipient_emails'],
                                       'sender_email': row['sender_email'],
                                       'has_address_headers': isinstance(
                                           (row['raw_data'] or {}).get('address_headers_v1'), dict)}})
            box, _ = connect_mailbox(args.actor)
            try:
                candidates = []
                for name in (row.get('folder'), folder, 'Sent Messages'):
                    if name and name not in candidates:
                        candidates.append(name)
                found = None
                for name in candidates:
                    try:
                        box.select(quote_folder(name), readonly=True)
                    except Exception:
                        continue
                    uid = search_uid(box, row['message_id'])
                    if uid:
                        found = (name, uid)
                        break
                if not found:
                    report.update({'found': False, 'searched_folders': candidates,
                                   'reason': '该邮箱已发送文件夹未找到此 Message-ID'})
                    print(json.dumps(report, ensure_ascii=False, indent=2))
                    return 2
                report['folder'] = found[0]
                headers = parse_headers(fetch(box, found[1]))
            finally:
                try: box.logout()
                except Exception: pass
            report['found'] = True
            report['headers'] = headers
            recipients = sorted(set(headers['to']) | set(headers['cc']))
            report['proposed'] = {'recipient_emails': recipients,
                                  'sender_email': (headers['from'] or [None])[0],
                                  'address_headers_v1': {'to': headers['to'], 'cc': headers['cc']}}
            if args.apply:
                if report['current']['has_address_headers']:
                    report['state'] = 'skipped_headers_present'
                elif row['recipient_emails']:
                    report['state'] = 'skipped_recipients_present'
                else:
                    cur.execute('''UPDATE customer_email_interactions
                        SET recipient_emails=%s,sender_email=COALESCE(sender_email,%s),
                            raw_data=jsonb_set(COALESCE(raw_data,'{}'::jsonb),
                                '{address_headers_v1}',%s,true)
                        WHERE id=%s AND actor_userid=%s AND mailbox=%s
                          AND (recipient_emails IS NULL OR cardinality(recipient_emails)=0)''',
                                (recipients, report['proposed']['sender_email'],
                                 Jsonb(report['proposed']['address_headers_v1']),
                                 row['id'], args.actor, row['mailbox']))
                    report['writes'] = cur.rowcount
                    report['state'] = 'written' if cur.rowcount else 'not_written'
        if args.apply:
            conn.commit()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
