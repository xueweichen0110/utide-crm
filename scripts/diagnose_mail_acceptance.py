"""Read-only, targeted test acceptance diagnostics. No APPEND, STORE, EXPUNGE or searches online."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import uuid


def digest(raw):return hashlib.sha256(raw).hexdigest()


def inspect_draft(box,folder,row):
    from app.mail.pilot import quote_folder
    out={'saved_state':row['state']}
    caps={c.decode().upper() if isinstance(c,bytes) else c.upper() for c in box.capabilities}
    out['cached_uidplus']='UIDPLUS' in caps
    status,data=box.capability()
    live=b' '.join(x for x in data if isinstance(x,bytes)).upper().split() if status=='OK' else []
    out['live_uidplus']=b'UIDPLUS' in live
    status,_=box.select(quote_folder(folder),readonly=True)
    out['readonly_select_ok']=status=='OK'
    if status!='OK':return out
    status,found=box.uid('SEARCH',None,'HEADER','X-Utide-Draft-ID',str(row['id']))
    uids=found[0].split() if status=='OK' and found and found[0] else []
    out['search_ok']=status=='OK';out['matching_drafts']=len(uids)
    out['matching_drafts_including_deleted']=len(uids)
    status,active=box.uid('SEARCH',None,'UNDELETED','HEADER','X-Utide-Draft-ID',str(row['id']))
    uids=active[0].split() if status=='OK' and active and active[0] else []
    out['undeleted_search_ok']=status=='OK';out['matching_undeleted_drafts']=len(uids)
    if len(uids)!=1:return out
    status,parts=box.uid('FETCH',uids[0],'(BODY.PEEK[])')
    raw=next((x[1] for x in parts if isinstance(x,tuple) and isinstance(x[1],bytes)),b'') if status=='OK' else b''
    result=row.get('result')
    try:result=json.loads(result) if isinstance(result,str) else result
    except (ValueError,TypeError):result=None
    expected=result.get('raw_hash') if isinstance(result,dict) else None
    out.update(fetch_ok=bool(raw),saved_hash_present=bool(expected),
        exact_hash_matches=bool(raw and expected and digest(raw)==expected),
        normalized_hash_matches=bool(raw and expected and digest(raw.replace(b'\r\n',b'\n'))==expected))
    return out


def budget_summary(root,actor,batch_id,item):
    scope=json.dumps([actor,'batch:'+str(batch_id),str(item['id'])+':'+item['input'].get('company_name','')],ensure_ascii=False,separators=(',',':'))
    directory=Path(root)/'.private/mail_research'/digest(actor.encode())[:32]
    output={}
    for kind in ('search','fetch'):
        path=directory/(digest((kind+'\n'+scope).encode())+'.json')
        if not path.exists():output[kind]={'ledger_exists':False};continue
        try:
            state=json.loads(path.read_text(encoding='utf-8'));entries=list(state.get('entries',{}).values())
            output[kind]={'ledger_exists':True,'used':state.get('used'),
                'success_entries':sum(bool(x.get('success')) for x in entries),
                'error_categories':sorted({str(x.get('error','unknown')) for x in entries if not x.get('success')})}
        except (ValueError,OSError,TypeError):output[kind]={'ledger_exists':True,'readable':False}
    return output


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--draft-id',type=uuid.UUID,required=True)
    p.add_argument('--batch-prefix',required=True)
    p.add_argument('--imap-read-only',action='store_true')
    a=p.parse_args()
    if not re.fullmatch(r'[a-f0-9]{8,36}',a.batch_prefix):raise SystemExit('Invalid batch prefix')
    from app.db import get_connection
    from psycopg.rows import dict_row
    from app.mail.pilot import connect_mailbox
    with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION READ ONLY')
        cur.execute("SET LOCAL statement_timeout='10s'")
        cur.execute('SELECT current_database() AS database')
        db=cur.fetchone()['database']
        if db!='utide_test':raise SystemExit('Diagnostic restricted to utide_test; no mailbox access performed')
        cur.execute('SELECT id,actor_userid,state,result FROM mail_pilot_actions WHERE id=%s',(a.draft_id,))
        draft=cur.fetchone()
        cur.execute('SELECT id,actor_userid FROM mail_batches WHERE id::text LIKE %s LIMIT 2',(a.batch_prefix+'%',))
        batches=cur.fetchall()
        items=[]
        if len(batches)==1:
            cur.execute('SELECT id,row_number,input,state FROM mail_batch_items WHERE batch_id=%s ORDER BY row_number',(batches[0]['id'],))
            items=cur.fetchall()
    out={'database':db,'read_only':True,'draft_found':bool(draft),'batch_matches':len(batches)}
    if draft:
        out['draft']={'saved_state':draft['state']}
        if a.imap_read_only:
            box=None
            try:
                box,folder=connect_mailbox(draft['actor_userid'])
                out['draft']=inspect_draft(box,folder,draft)
            except Exception as error:out['draft']['diagnostic_error_type']=type(error).__name__
            finally:
                if box:
                    try:box.logout()
                    except Exception:pass
    if len(batches)==1:
        out['batch_items']=[{'item_id':i['id'],'row_number':i['row_number'],
            'company_name':i['input'].get('company_name',''),'contact_name':i['input'].get('contact_name',''),
            'email_present':bool(i['input'].get('email')),'website_present':bool(i['input'].get('website')),
            'state':i['state'],'controlled_budget':budget_summary('/app',batches[0]['actor_userid'],batches[0]['id'],i)} for i in items]
    print(json.dumps(out,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
