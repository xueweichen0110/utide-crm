"""Read-only, redacted OpenClaw transcript diagnostics. No network or writes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from datetime import datetime, timezone

def tag(value):
    return hashlib.sha256(str(value).encode()).hexdigest()[:16] if value else None

def token_shape(value):
    if value is None: return None
    if not isinstance(value,str): return {'value_type':type(value).__name__}
    return {'length':len(value),'mail_prefix':value.startswith('mp.'),
            'batch_prefix':value.startswith('mb.'),'surrounding_whitespace':value!=value.strip(),
            'looks_redacted':bool(re.search(r'redact|masked|hidden|脱敏|隐藏|\*{3}',value,re.I))}

def scrub(value):
    text=str(value)
    text=re.sub(r'\b(?:mp|mb|lc)\.[A-Za-z0-9_-]+','[TOKEN]',text)
    text=re.sub(r'[^\s<>@]+@[^\s<>@]+','[EMAIL]',text)
    text=re.sub(r'https?://\S+','[URL]',text)
    return text[:600]

def decode(value):
    if isinstance(value,str):
        try: return json.loads(value)
        except (ValueError,TypeError): return {}
    return value if isinstance(value,dict) else {}

def summarize(raw):
    event=decode(raw)
    message=decode(event.get('message')) or event
    content=message.get('content',[])
    if not isinstance(content,list): content=[]
    out=[]
    for block in content:
        if not isinstance(block,dict): continue
        name=block.get('name') or block.get('function',{}).get('name')
        if name=='utide_agent_command':
            args=decode(block.get('arguments',block.get('input',{})))
            action=args.get('mail_action') or args.get('mail_batch_action') or {}
            if not action and not args.get('confirmation_token'): continue
            out.append({'kind':'call','call_id':block.get('id'),
                        'action':action.get('action','confirm'),
                        'token_tag':tag(args.get('confirmation_token')),
                        'token_shape':token_shape(args.get('confirmation_token')),
                        'draft_id':action.get('edit_id'), 'batch_id':action.get('batch_id')})
    if message.get('role') in ('toolResult','tool') and message.get('toolName',message.get('name'))=='utide_agent_command':
        results=[]
        for block in content:
            if isinstance(block,dict) and block.get('type')=='text':
                data=decode(block.get('text'))
                if data: results.append(data)
        details=decode(message.get('details'))
        if details: results.append(details)
        for result in results:
            # Whitelist fields: never print successful preview text, body, or arguments.
            item={k:result[k] for k in ('type','state','draft_id','expires_in_minutes') if k in result}
            item.update(kind='result',call_id=message.get('toolCallId'),token_tag=tag(result.get('confirmation_token')))
            if result.get('confirmation_token'): item['token_shape']=token_shape(result['confirmation_token'])
            if result.get('type') in ('error','forbidden','blocked'):
                item['error_message']=scrub(result.get('message',''))
            out.append(item)
        if not results:
            out.append({'kind':'unparsed_result','call_id':message.get('toolCallId'),
                        'is_error':message.get('isError'), 'content_types':[b.get('type') for b in content if isinstance(b,dict)]})
    return out

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--database',default='/root/openclaw-data/agents/wecom-crm-production/agent/openclaw-agent.sqlite')
    parser.add_argument('--date',default='2026-10-23')
    args=parser.parse_args()
    p=Path(args.database).resolve()
    if not p.is_file(): raise SystemExit('Database not found')
    start=datetime.fromisoformat(args.date).replace(tzinfo=timezone.utc).timestamp()
    conn=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=5)
    conn.execute('PRAGMA query_only=ON')
    try:
        rows=conn.execute('''SELECT session_id,seq,event_json,created_at FROM transcript_events
          WHERE (created_at>=? AND created_at<?) OR (created_at>=? AND created_at<?)
          ORDER BY created_at,seq LIMIT 20000''',(start,start+86400,start*1000,(start+86400)*1000))
        count=0
        for session,seq,raw,time in rows:
            for item in summarize(raw):
                item.update(session_tag=tag(session),seq=seq,time_utc=datetime.fromtimestamp(time/1000 if time>1e11 else time,timezone.utc).isoformat())
                print(json.dumps(item,ensure_ascii=False));count+=1
        print(json.dumps({'diagnostic_records':count,'read_only':True}))
    finally: conn.close()

if __name__=='__main__': main()
