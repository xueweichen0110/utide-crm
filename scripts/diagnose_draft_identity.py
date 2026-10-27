"""Targeted read-only test mailbox identity diagnosis; never print message content."""
import argparse
from email import policy
from email.parser import BytesParser
from email.message import EmailMessage
import hashlib
import json
import re
import uuid


def describe(raw, metadata, uid, expected, payload=None):
    message=BytesParser(policy=policy.default).parsebytes(raw)
    text=[]
    for part in message.walk():
        if part.get_content_type()=='text/plain' and part.get_content_disposition()!='attachment':
            value=part.get_payload(decode=True)
            if value is not None:text.append(value.decode(part.get_content_charset() or 'utf-8',errors='replace'))
    canonical='\n'.join(text).replace('\r\n','\n')
    stamp=re.search(rb'INTERNALDATE "([^"]+)"',metadata)
    flags=re.search(rb'FLAGS \(([^)]*)\)',metadata)
    result={'uid':uid.decode('ascii'),'internal_date':stamp.group(1).decode('ascii') if stamp else None,
        'flags':flags.group(1).decode('ascii',errors='replace') if flags else None,
        'draft_header':str(message.get('X-Utide-Draft-ID','')),
        'message_id':str(message.get('Message-ID','')),'message_date':str(message.get('Date','')),
        'raw_matches_saved':bool(expected and hashlib.sha256(raw).hexdigest()==expected),
        'normalized_matches_saved':bool(expected and hashlib.sha256(raw.replace(b'\r\n',b'\n')).hexdigest()==expected),
        'text_fingerprint':hashlib.sha256(canonical.encode()).hexdigest()[:24],
        'text_characters':len(canonical),'mime_types':sorted({p.get_content_type() for p in message.walk()})}
    if isinstance(payload,dict):
        original=EmailMessage();original.set_content(payload.get('body',''))
        expected_body=original.get_content().replace('\r\n','\n')
        result['saved_payload_comparison']={
            'subject_matches':str(message.get('Subject',''))==payload.get('subject',''),
            'to_matches':str(message.get('To',''))==payload.get('to',''),
            'body_matches':canonical==expected_body,
            'body_matches_ignoring_final_newlines':canonical.rstrip('\n')==expected_body.rstrip('\n'),
            'expected_text_characters':len(expected_body),
            'plain_text_parts':len(text),
            'attachment_count':sum(p.get_content_disposition()=='attachment' for p in message.walk()),
        }
    return result


def inspect(box,folder,row):
    from app.mail.pilot import quote_folder
    if box.select(quote_folder(folder),readonly=True)[0]!='OK':raise RuntimeError('readonly_select_failed')
    status,found=box.uid('SEARCH',None,'UNDELETED','HEADER','X-Utide-Draft-ID',str(row['id']))
    if status!='OK':raise RuntimeError('search_failed')
    uids=found[0].split() if found and found[0] else []
    result=row.get('result')
    try:result=json.loads(result) if isinstance(result,str) else result
    except (ValueError,TypeError):result=None
    expected=result.get('raw_hash') if isinstance(result,dict) else None
    records=[]
    for uid in uids[:10]:
        status,parts=box.uid('FETCH',uid,'(UID FLAGS INTERNALDATE BODY.PEEK[])')
        pair=next((p for p in parts if isinstance(p,tuple) and len(p)>1 and isinstance(p[1],bytes)),None) if status=='OK' else None
        records.append(describe(pair[1],pair[0],uid,expected,row.get('payload')) if pair else {'uid':uid.decode(),'fetch_ok':False})
    return {'undeleted_matches':len(uids),'truncated':len(uids)>10,'messages':records}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--draft-id',type=uuid.UUID)
    parser.add_argument('--subject',default='邮箱验收测试')
    args=parser.parse_args()
    from app.db import get_connection
    from psycopg.rows import dict_row
    with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION READ ONLY')
        cur.execute("SET LOCAL statement_timeout='10s'")
        cur.execute('SELECT current_database() AS name')
        if cur.fetchone()['name']!='utide_test':raise SystemExit('Restricted to utide_test')
        if not args.draft_id:
            cur.execute("SELECT id,actor_userid,state,payload->>'edit_id' AS edit_id,created_at,updated_at FROM mail_pilot_actions WHERE payload->>'subject'=%s ORDER BY created_at DESC LIMIT 12",(args.subject,))
            print(json.dumps({'read_only':True,'actions':cur.fetchall()},default=str,ensure_ascii=False,indent=2));return
        cur.execute('SELECT id,actor_userid,state,result,payload FROM mail_pilot_actions WHERE id=%s',(args.draft_id,))
        row=cur.fetchone()
    if not row:raise SystemExit('Draft action not found')
    from app.mail.pilot import connect_mailbox
    box=None
    try:
        box,folder=connect_mailbox(row['actor_userid'])
        output=inspect(box,folder,row)
        print(json.dumps({'read_only':True,'action_id':str(row['id']),'state':row['state'],**output},ensure_ascii=False,indent=2))
    except Exception as error:
        raise SystemExit('Read-only diagnostic failed: '+type(error).__name__) from None
    finally:
        if box:
            try:box.logout()
            except Exception:pass


if __name__=='__main__':main()
