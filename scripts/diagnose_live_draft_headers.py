"""Read-only draft diagnosis. Never exports bodies, addresses or credentials."""
import argparse
from email import policy
from email.parser import BytesParser, BytesHeaderParser
from email.utils import getaddresses
import json
import re
import uuid


def compare_candidate_content(raw, row):
    if not raw or len(raw)>200000:raise RuntimeError('candidate_size_unsupported')
    message=BytesParser(policy=policy.default).parsebytes(raw)
    parts=list(message.walk())
    result={'mime_types':[p.get_content_type() for p in parts],
        'mime_defects':[type(d).__name__ for p in parts for d in p.defects],
        'attachment_parts':sum(p.get_content_disposition()=='attachment' or bool(p.get_filename()) for p in parts),
        'other_leaf_parts':sum(not p.is_multipart() and p.get_content_type() not in ('text/plain','text/html') for p in parts)}
    plain=[p for p in parts if p.get_content_type()=='text/plain' and not p.is_multipart()
           and p.get_content_disposition()!='attachment' and not p.get_filename()]
    result['plain_parts']=len(plain)
    if len(plain)==1:
        try:
            body=plain[0].get_payload(decode=True).decode(plain[0].get_content_charset() or 'ascii',errors='strict')
            base=row['payload']['body']
            def lines(value):return [line.rstrip() for line in value.replace('\r\n','\n').splitlines() if line.strip()]
            original,current=lines(base),lines(body)
            prefix=bool(original) and current[:len(original)]==original
            result.update(plain_characters=len(body),original_plain_characters=len(base),
                original_nonblank_lines_are_prefix=prefix,
                additional_nonblank_lines=len(current)-len(original) if prefix else None)
        except (ValueError,TypeError,LookupError,UnicodeError):result['plain_decode_failed']=True
    return result


def inspect_recent(box, folder, row, limit=20, candidate_uid=None):
    from app.mail.pilot import build_message, quote_folder
    if box.select(quote_folder(folder), readonly=True)[0] != 'OK':
        raise RuntimeError('readonly_select_failed')
    status, found = box.uid('SEARCH', None, 'UNDELETED', 'ALL')
    if status != 'OK':raise RuntimeError('search_failed')
    uids = list(dict.fromkeys(found[0].split())) if found and found[0] else []
    if any(not uid.isdigit() for uid in uids):raise RuntimeError('invalid_uid_list')
    uids.sort(key=int)
    expected = build_message(row['mailbox'], row['id'], row['payload'])
    def title(value):
        return re.sub(r'^\[待补收件人[^\]]*\]\s*', '', str(value)).strip()
    records=[]
    for uid in uids[-limit:]:
        status, parts = box.uid('FETCH', uid, '(UID FLAGS INTERNALDATE BODY.PEEK[HEADER])')
        pair = next((p for p in (parts or []) if isinstance(p,tuple) and len(p)>1
                     and isinstance(p[1],bytes)),None) if status=='OK' else None
        if not pair or not pair[1] or len(pair[1])>64000:
            records.append({'uid':uid.decode(),'headers_read':False});continue
        message=BytesHeaderParser(policy=policy.default).parsebytes(pair[1])
        metadata=pair[0] if isinstance(pair[0],bytes) else b''
        date=re.search(rb'INTERNALDATE "([^"]+)"',metadata)
        record={'uid':uid.decode(),'headers_read':True,
            'internal_date':date.group(1).decode('ascii',errors='replace') if date else None,
            'content_type':message.get_content_type(),
            'header_defects':len(message.defects)+sum(len(getattr(v,'defects',())) for _,v in message.items()),
            'draft_id_headers':len(message.get_all('X-Utide-Draft-ID',[])),
            'message_id_headers':len(message.get_all('Message-ID',[])),
            'subject_matches_without_pending_prefix':title(message.get('Subject',''))==title(expected['Subject'])}
        for name,label in (('X-Utide-Draft-ID','draft_id'),('Message-ID','message_id'),
                           ('Subject','subject'),('From','from'),('To','to'),
                           ('In-Reply-To','in_reply_to'),('References','references')):
            values=[str(v).strip() for v in message.get_all(name,[])]
            original=[str(v).strip() for v in expected.get_all(name,[])]
            record[label+'_matches']=values==original
        for name in ('From','To','Cc','Bcc'):
            def addresses(value):
                return sorted(address.casefold() for _,address in getaddresses([str(v) for v in value.get_all(name,[])]) if address)
            record[name.lower()+'_addresses_match']=addresses(message)==addresses(expected)
        records.append(record)
    report={'undeleted_drafts':len(uids),'inspected':len(records),'truncated':len(uids)>limit,
            'scan':'last_uids_not_a_latest_selection_rule','messages':records}
    if candidate_uid is not None:
        uid=str(candidate_uid).encode('ascii')
        if uid not in uids:raise RuntimeError('candidate_uid_not_in_undeleted_drafts')
        status,parts=box.uid('FETCH',uid,'(UID BODY.PEEK[]<0.200001>)')
        raw=next((p[1] for p in (parts or []) if isinstance(p,tuple) and len(p)>1
                  and isinstance(p[1],bytes)),b'') if status=='OK' else b''
        report['candidate_content']={'uid':str(candidate_uid),**compare_candidate_content(raw,row)}
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--draft-id',required=True,type=uuid.UUID)
    parser.add_argument('--expected-database',choices=('utide_test','utide_crm'),default='utide_test')
    parser.add_argument('--candidate-uid',type=int,help='Explicitly inspect this undeleted draft body; output comparisons only')
    args=parser.parse_args()
    if args.candidate_uid is not None and not 0<args.candidate_uid<2**32:parser.error('Invalid candidate UID')
    from app.db import get_connection
    from psycopg.rows import dict_row
    with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION READ ONLY')
        cur.execute("SET LOCAL statement_timeout='10s'")
        cur.execute('SELECT current_database() AS name')
        if cur.fetchone()['name']!=args.expected_database:raise SystemExit('Database guard mismatch')
        cur.execute('SELECT id,actor_userid,mailbox,state,payload,created_at FROM mail_pilot_actions WHERE id=%s',(args.draft_id,))
        row=cur.fetchone()
        if not row:raise SystemExit('Draft action not found in selected database; verify robot and draft id')
        cur.execute("""SELECT id,state,payload->>'edit_id' AS edit_id,created_at,updated_at
            FROM mail_pilot_actions WHERE actor_userid=%s AND mailbox=%s
            AND (id=%s OR payload->>'edit_id'=%s) ORDER BY created_at DESC LIMIT 12""",
            (row['actor_userid'],row['mailbox'],args.draft_id,str(args.draft_id)))
        actions=cur.fetchall()
    from app.mail.pilot import connect_mailbox
    box=None
    try:
        box,folder=connect_mailbox(row['actor_userid'])
        report=inspect_recent(box,folder,row,candidate_uid=args.candidate_uid)
        print(json.dumps({'read_only':True,'original_id':str(row['id']),'original_state':row['state'],
                          'actions':actions,**report},default=str,ensure_ascii=False,indent=2))
    except Exception as error:
        raise SystemExit('Header diagnosis failed: '+type(error).__name__) from None
    finally:
        if box:
            try:box.logout()
            except Exception:pass


if __name__=='__main__':main()
