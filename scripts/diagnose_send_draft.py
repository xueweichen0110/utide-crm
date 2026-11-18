"""Read one draft with BODY.PEEK; report structure only. Never SMTP or writes."""
import argparse
import json
from email import policy
from email.parser import BytesParser
from app.db import get_connection
from app.access_control import load_principal
from app.mail.pilot import PilotService,build_message,exact_draft_candidates,same_draft_content,quote_folder
from app.mail.draft_recovery import parse_live

HEADERS=('From','To','Cc','Bcc','Sender','Reply-To','Subject','Message-ID',
         'X-Utide-Draft-ID','In-Reply-To','References','Content-Type','Content-Transfer-Encoding','MIME-Version')
SAFE_REASONS={'Duplicate address header','Malformed address header','Duplicate critical header',
    'Resent draft','Malformed critical header','Changed sender routing','Changed sender',
    'Additional recipient','Changed recipient','Changed thread','Draft size unsupported',
    'Recovery identity mismatch','Draft identity mismatch','Missing message identity',
    'Unsupported MIME or attachment','Duplicate MIME header','Unsupported MIME alternatives',
    'Unsupported MIME structure','Draft too large','Missing text body'}

def inspect(raw,old):
    actual=BytesParser(policy=policy.default).parsebytes(raw)
    expected=build_message(old['mailbox'],old['id'],old['payload'])
    result={'mime_types':[part.get_content_type() for part in actual.walk()],
        'raw_size':len(raw),'parser_defects':[type(d).__name__ for d in actual.defects],
        'strict_content_match':same_draft_content(raw,old),
        'headers':{name:{'count':len(actual.get_all(name,[])),
            'matches_saved':[str(v) for v in actual.get_all(name,[])]==[str(v) for v in expected.get_all(name,[])],
            'defects':[type(d).__name__ for v in actual.get_all(name,[]) for d in getattr(v,'defects',())]}
            for name in HEADERS},
        'has_attachment':any(p.get_filename() or p.get_content_disposition()=='attachment' for p in actual.walk())}
    try:
        live=parse_live(raw,old)
        result['shared_parser_ok']=True
        result['body_matches_saved']=live['payload']['body'].rstrip()==old['payload']['body'].replace('\r\n','\n').rstrip()
    except Exception as error:
        result['shared_parser_ok']=False
        result['shared_parser_reason']=str(error) if str(error) in SAFE_REASONS else type(error).__name__
    return result

def main():
    import uuid
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--draft-id',required=True,type=uuid.UUID);a=p.parse_args()
    stage='database';box=None
    try:
        with get_connection() as conn:
            conn.execute('SET TRANSACTION READ ONLY')
            row=conn.execute('SELECT actor_userid,state FROM mail_pilot_actions WHERE id=%s',(str(a.draft_id),)).fetchone()
        if not row:raise ValueError('not_found')
        stage='identity';principal=load_principal(row[0]);pilot=PilotService();address=pilot.authorize(principal,'read')
        old=pilot.store.draft(principal,address,str(a.draft_id))
        stage='imap_readonly';box,folder=pilot.connector(principal.userid)
        if box.select(quote_folder(folder),readonly=True)[0]!='OK':raise ValueError('folder_unavailable')
        stage='exact_identity_lookup';uid,raw=exact_draft_candidates(box,old)
        result=inspect(raw,old);result.update(read_only=True,smtp_attempted=False,saved_state=row[1])
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except Exception as error:
        print(json.dumps({'read_only':True,'smtp_attempted':False,'failed_stage':stage,
            'error_type':type(error).__name__,'error_code':getattr(error,'code',None)},ensure_ascii=False))
        raise SystemExit(1)
    finally:
        if box:
            try:box.logout()
            except Exception:pass

if __name__=='__main__':main()
