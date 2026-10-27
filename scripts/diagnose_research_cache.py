"""Read only one test batch's existing research ledger; no networking or budget reset."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import uuid


def cached_search(root,actor,batch_id,item):
    company=item['input'].get('company_name','')
    scope=json.dumps([actor,'batch:'+str(batch_id),str(item['id'])+':'+company],ensure_ascii=False,separators=(',',':'))
    digest=lambda text:hashlib.sha256(text.encode()).hexdigest()
    path=Path(root)/'.private/mail_research'/digest(actor)[:32]/(digest('search\n'+scope)+'.json')
    out={'item_id':item['id'],'row_number':item['row_number'],'company_name':company,
         'contact_name_present':bool(item['input'].get('contact_name')),
         'website_present':bool(item['input'].get('website')),
         'email_present':bool(item['input'].get('email')),'ledger_exists':path.is_file()}
    if not path.is_file():return out
    if path.stat().st_size>1024*1024:raise ValueError('Ledger unexpectedly large')
    state=json.loads(path.read_text(encoding='utf-8'))
    out.update(used=state.get('used'),last_modified_utc=datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat(),entries=[])
    for query,result in list(state.get('entries',{}).items())[:2]:
        pages=result.get('data',{}).get('web',[]) if isinstance(result,dict) else []
        out['entries'].append({'query':query[:1000],'query_characters':len(query),
            'success':result.get('success'),'error':result.get('error'),
            'retained_results':len(pages),'results':[
                {'title':str(p.get('title',''))[:160],'url':str(p.get('url',''))[:1000],
                 'score':p.get('score'),'description_characters':len(p.get('description','')),
                 'company_literal_in_title':company.casefold() in str(p.get('title','')).casefold() if company else False}
                for p in pages[:4]],
            'provider_request_id':result.get('provider',{}).get('request_id')})
    return out


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch-id',required=True,type=uuid.UUID)
    parser.add_argument('--subject',default='邮箱验收测试')
    args=parser.parse_args()
    from app.db import get_connection
    from psycopg.rows import dict_row
    with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION READ ONLY');cur.execute("SET LOCAL statement_timeout='10s'")
        cur.execute('SELECT current_database() AS name')
        if cur.fetchone()['name']!='utide_test':raise SystemExit('Restricted to utide_test')
        cur.execute('SELECT id,actor_userid FROM mail_batches WHERE id=%s',(args.batch_id,))
        batch=cur.fetchone()
        if not batch:raise SystemExit('Batch not found')
        cur.execute('SELECT id,row_number,input,state FROM mail_batch_items WHERE batch_id=%s ORDER BY row_number LIMIT 20',(args.batch_id,))
        items=cur.fetchall()
        cur.execute("SELECT id,state,payload->>'edit_id' AS edit_id,created_at,updated_at FROM mail_pilot_actions WHERE actor_userid=%s AND payload->>'subject'=%s ORDER BY created_at DESC LIMIT 8",(batch['actor_userid'],args.subject))
        actions=cur.fetchall()
    output={'read_only':True,'network_calls':0,'database':'utide_test','batch_id':str(args.batch_id),
        'research':[cached_search('/app',batch['actor_userid'],batch['id'],item) for item in items],
        'draft_actions_same_actor':actions,
        'limits':'Existing post-filter cache only; original provider pages and per-turn network counts cannot be reconstructed. No budgets changed.'}
    print(json.dumps(output,ensure_ascii=False,default=str,indent=2))


if __name__=='__main__':main()
