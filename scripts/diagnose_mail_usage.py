"""Read-only transcript usage summary. Never exports message/tool contents."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3


def collect(rows):
    groups = {}
    for session, raw in rows:
        try:
            event = json.loads(raw)
            msg = event.get('message', event)
            if not isinstance(msg, dict):
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        key = hashlib.sha256(str(session).encode()).hexdigest()[:16]
        g = groups.setdefault(key, dict(messages=Counter(), tools=Counter(),
            result_chars=Counter(), usage=Counter(), costs=Counter(),
            usage_records=0, input_samples=[], models=Counter()))
        role = msg.get('role', 'unknown')
        g['messages'][role] += 1
        usage = msg.get('usage')
        if role == 'assistant' and isinstance(usage, dict):
            g['usage_records'] += 1
            for field in ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens',
                          'prompt_tokens', 'completion_tokens', 'total_tokens'):
                val = usage.get(field)
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    g['usage'][field] += val
            cost = usage.get('cost', {})
            if isinstance(cost, dict):
                for field in ('input', 'output', 'cacheRead', 'cacheWrite', 'total'):
                    val = cost.get(field)
                    if isinstance(val, (int, float)):
                        g['costs'][field] += val
            # Report raw fields separately; providers differ on cache inclusion.
            val = usage.get('input', usage.get('prompt_tokens'))
            if isinstance(val, (int, float)):
                g['input_samples'].append(val)
            model = msg.get('model')
            if isinstance(model, str):
                g['models'][model] += 1
        content = msg.get('content', [])
        if not isinstance(content, list):
            content = []
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get('type') in ('toolCall', 'tool_use', 'functionCall'):
                name = block.get('name', 'unknown')
                g['tools'][name] += 1
        if role in ('toolResult', 'tool'):
            name = msg.get('toolName', msg.get('name', 'unknown'))
            g['result_chars'][name] += sum(len(b.get('text', '')) for b in content
                if isinstance(b, dict) and isinstance(b.get('text'), str))
    for g in groups.values():
        samples = g.pop('input_samples')
        g['input_per_record'] = {'min': min(samples), 'max': max(samples),
            'mean': round(sum(samples) / len(samples))} if samples else None
    return groups


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--database', default='/root/openclaw-data/agents/wecom-crm-production/agent/openclaw-agent.sqlite')
    p.add_argument('--start', default='2026-10-23T13:19:00+08:00')
    p.add_argument('--end', default='2026-10-23T14:16:00+08:00')
    args = p.parse_args()
    dates = [datetime.fromisoformat(s) for s in (args.start, args.end)]
    if any(d.tzinfo is None for d in dates):
        p.error('Times must include timezone')
    start, end = [d.timestamp() for d in dates]
    if end <= start:
        p.error('End must be after start')
    path = Path(args.database).resolve()
    if not path.is_file():
        p.error('Database not found')
    conn = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=5)
    try:
        conn.execute('PRAGMA query_only=ON')
        rows = conn.execute('''SELECT session_id,event_json FROM transcript_events
            WHERE (created_at>=? AND created_at<?) OR (created_at>=? AND created_at<?)
            ORDER BY created_at,seq''', (start,end,start*1000,end*1000))
        print(json.dumps({'start':args.start,'end':args.end,'sessions':collect(rows),
            'read_only':True,'note':'Raw usage fields; costs are recorded estimates, not provider invoices. Character counts are not tokens.'},
            ensure_ascii=False, indent=2))
    finally:
        conn.close()


if __name__ == '__main__':
    main()
