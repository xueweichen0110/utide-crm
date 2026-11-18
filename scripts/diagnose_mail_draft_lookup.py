"""Read-only DB/IMAP candidate diagnostics. No message content, SMTP or mailbox writes."""
import argparse
import json
import re
from email import policy
from email.parser import BytesParser
from app.db import get_connection
from app.access_control import load_principal
from app.mail.pilot import PilotService, quote_folder
from app.mail.draft_recovery import parse_live


def probe(box, old):
    status, found = box.uid('SEARCH', None, 'UNDELETED', 'HEADER', 'X-Utide-Draft-ID', str(old['id']))
    uids = list(dict.fromkeys(found[0].split())) if found and found[0] else []
    result = {'search_ok':status == 'OK', 'candidate_count':len(uids), 'candidates':[]}
    if status != 'OK' or len(uids) > 20:
        return result
    for uid in uids:
        item = {'position':len(result['candidates']) + 1}
        try:
            status, parts = box.uid('FETCH', uid, '(BODY.PEEK[]<0.200001>)')
            chunks = [p[1] for p in (parts or []) if isinstance(p, tuple) and len(p)>1 and isinstance(p[1], bytes)]
            item.update(fetch_ok=status=='OK', literal_count=len(chunks), literal_sizes=[len(b) for b in chunks])
            raw = chunks[0] if chunks and status=='OK' else b''
            item.update(empty=not raw, oversize=len(raw)>200000)
            if raw and len(raw)<=200000:
                message=BytesParser(policy=policy.default).parsebytes(raw)
                item['parser_defects']=[type(d).__name__ for d in message.defects]
                item['identity_matches']=any(str(v).strip()==str(old['id']) for v in message.get_all('X-Utide-Draft-ID',[]))
                if item['identity_matches']:
                    try:
                        parse_live(raw,old);item['shared_parser_ok']=True
                    except Exception as error:
                        item['shared_parser_ok']=False
                        safe={'Changed recipient','Changed sender','Draft identity mismatch','Missing message identity','Duplicate critical header','Unsupported MIME or attachment'}
                        item['shared_parser_reason']=str(error) if str(error) in safe else type(error).__name__
        except Exception as error:
            item['error_type']=type(error).__name__
        result['candidates'].append(item)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--id-prefix',required=True);a=p.parse_args()
    prefix=a.id_prefix.lower()
    if not re.fullmatch('[0-9a-f-]{8,36}',prefix):raise SystemExit('Expected UUID or unique UUID prefix')
    box=None;stage='database'
    try:
        with get_connection() as conn:
            conn.execute('SET TRANSACTION READ ONLY')
            rows=conn.execute('SELECT id,actor_userid,state,payload FROM mail_pilot_actions WHERE id::text LIKE %s LIMIT 2',(prefix+'%',)).fetchall()
        if len(rows)!=1:raise ValueError('prefix_not_unique_or_missing')
        identifier,actor,state,payload=rows[0]
        # A failed edit proposal points to the existing draft; inspect that draft, not a nonexistent pending MIME.
        target=str((payload or {}).get('edit_id') or identifier)
        stage='identity';principal=load_principal(actor);pilot=PilotService();address=pilot.authorize(principal,'read')
        old=pilot.store.draft(principal,address,target)
        stage='imap_readonly';box,folder=pilot.connector(principal.userid)
        if box.select(quote_folder(folder),readonly=True)[0]!='OK':raise ValueError('folder_unavailable')
        stage='candidate_lookup';result=probe(box,old)
        result.update(read_only=True,smtp_attempted=False,record_state=state,following_edit_target=target!=str(identifier))
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except Exception as error:
        print(json.dumps({'read_only':True,'smtp_attempted':False,'failed_stage':stage,'error_type':type(error).__name__,'error_code':getattr(error,'code',None)},ensure_ascii=False))
        raise SystemExit(1)
    finally:
        if box:
            try:box.logout()
            except Exception:pass
if __name__=='__main__':main()
