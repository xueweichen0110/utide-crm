"""Read-only metadata drilldown for one mail task; never prints raw content."""
import argparse
from collections import Counter
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import re
import sqlite3


def tag(value):
    return hashlib.sha256(value.encode()).hexdigest()[:16]


def decode(value):
    if isinstance(value, dict):
        return value
    try:
        result = json.loads(value)
        return result if isinstance(result, dict) else {}
    except (ValueError, TypeError):
        return {}


def command_info(args):
    args = decode(args)
    text = args.get('command', args.get('cmd', ''))
    text = text if isinstance(text, str) else ''
    patterns = {
        'browser': r'\bbrowser\b|playwright|puppeteer',
        'search': r'\bsearch\b|搜索|检索',
        'http_fetch': r'\bcurl\b|\bwget\b|requests\.|fetch\(|https?://',
        'file_read': r'\bcat\b|\bread\b|read_text|readFile|Get-Content',
        'python': r'\bpython[23]?\b', 'node': r'\bnode\b',
        'skill_reference': r'SKILL\.md|[/\\]skills[/\\]',
        'mail_related': r'\bmail\b|draft|confirmation|邮箱|草稿',
    }
    return {'command_tag': tag(text) if text else None,
            'command_chars': len(text),
            'signals': [k for k, p in patterns.items() if re.search(p, text, re.I)]}


def inspect(rows, start):
    calls, timeline, before = [], [], Counter()
    by_id = {}
    pre_usage = None
    for seq, raw, stamp in rows:
        stamp = stamp / 1000 if stamp > 1e11 else stamp
        event = decode(raw)
        msg = decode(event.get('message')) or event
        content = msg.get('content', [])
        content = content if isinstance(content, list) else []
        role = msg.get('role', 'unknown')
        usage = msg.get('usage')
        safe_usage = {k: v for k, v in (usage or {}).items()
                      if k in ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens')
                      and isinstance(v, (int, float))} if isinstance(usage, dict) else {}
        if stamp < start:
            before[role + '_records'] += 1
            before[role + '_text_chars'] += sum(len(b.get('text', '')) for b in content
                if isinstance(b, dict) and isinstance(b.get('text'), str))
            if role == 'assistant' and safe_usage:
                pre_usage = safe_usage
            continue
        when = datetime.fromtimestamp(stamp, timezone(timedelta(hours=8))).isoformat()
        if role == 'assistant' and safe_usage:
            timeline.append({'seq': seq, 'time': when, 'usage': safe_usage})
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get('name') == 'exec' and b.get('type') in ('toolCall', 'tool_use', 'functionCall'):
                item = dict(seq=seq, time=when, **command_info(b.get('arguments', b.get('input'))))
                calls.append(item)
                if b.get('id'):
                    by_id[b['id']] = item
        if role in ('toolResult', 'tool') and msg.get('toolName', msg.get('name')) == 'exec':
            item = by_id.get(msg.get('toolCallId'))
            if item is None:
                item = {'seq':seq, 'time':when, 'unmatched_result':True}
                calls.append(item)
            text = '\n'.join(b['text'] for b in content if isinstance(b, dict) and isinstance(b.get('text'), str))
            item.update(result_chars=len(text), result_tag=tag(text), is_error=bool(msg.get('isError')),
                result_signals=[name for name, p in {
                    'html':r'<!doctype|<html|<script', 'json_like':r'^\s*[\[{]',
                    'timeout':r'timeout|timed out|超时', 'truncated':r'truncated|截断',
                    'process_running':r'Script running|session ID|Process running',
                }.items() if re.search(p, text, re.I)])
    repeat = Counter(x.get('command_tag') for x in calls if x.get('command_tag'))
    return {'prior_history_metadata':dict(before), 'last_usage_before_task':pre_usage,
            'exec_calls':calls, 'repeated_exact_commands':{k:v for k,v in repeat.items() if v>1},
            'model_usage_timeline':timeline}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--database', default='/root/openclaw-data/agents/wecom-crm-production/agent/openclaw-agent.sqlite')
    p.add_argument('--session-tag', default='a593926a75f4b04a')
    p.add_argument('--start', default='2026-10-23T13:19:00+08:00')
    p.add_argument('--end', default='2026-10-23T14:16:00+08:00')
    a = p.parse_args()
    dates = [datetime.fromisoformat(s) for s in (a.start,a.end)]
    if any(d.tzinfo is None for d in dates):
        p.error('Timezone required')
    start,end = [d.timestamp() for d in dates]
    if end <= start:
        p.error('Invalid time range')
    path = Path(a.database).resolve()
    if not path.is_file():
        p.error('Database not found')
    con = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=5)
    try:
        con.execute('PRAGMA query_only=ON')
        sessions = [s for (s,) in con.execute('SELECT DISTINCT session_id FROM transcript_events') if tag(str(s))==a.session_tag]
        if len(sessions)!=1:
            p.error('Target session not uniquely found')
        rows = con.execute('SELECT seq,event_json,created_at FROM transcript_events WHERE session_id=? ORDER BY seq',sessions)
        rows = (r for r in rows if (r[2]/1000 if r[2]>1e11 else r[2])<end)
        print(json.dumps({'session_tag':a.session_tag, 'start':a.start,'end':a.end,
            **inspect(rows,start), 'read_only':True,
            'limitations':'Signals are heuristic. Prior stored history is not proof of content sent to the model. Costs cannot be attributed to individual tool outputs from these records.'}, ensure_ascii=False,indent=2))
    finally:
        con.close()


if __name__=='__main__':
    main()
