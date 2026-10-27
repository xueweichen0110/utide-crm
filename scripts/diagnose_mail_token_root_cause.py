"""Read-only root-cause diagnosis for mail draft confirmation tokens.

Distinguishes three different failures that all look like "确认已失效":
  1. log/transport redaction - the recorded value is a placeholder (***), so nothing was really submitted;
  2. mismatch - a value was submitted but its hash matches no issued token (truncated, rewritten,
     copied from another session, or the pending row was lost on restart);
  3. claimed/expired/permission - the hash matches an issued row, so the cause is state,
     ownership or routing, not the token text.

Never deletes or cancels pending rows, never retries an action, never prints token text:
only length, prefix class and a truncated SHA-256 tag are emitted.
"""
import argparse
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

PLACEHOLDER = re.compile(r'redact|masked|hidden|脱敏|隐藏|\*{3}|\[TOKEN\]|\.\.\.|…', re.I)


def tag(value):
    return hashlib.sha256(str(value).encode()).hexdigest()[:16]


def digest(value):
    return hashlib.sha256(str(value).encode()).hexdigest()


def shape(value):
    if value is None:
        return None
    return {'length': len(value), 'prefix': value[:3] if len(value) >= 3 else value,
            'mail_prefix': value.startswith('mp.'), 'batch_prefix': value.startswith('mb.'),
            'whitespace': value != value.strip(),
            'looks_redacted': bool(PLACEHOLDER.search(value))}


def classify(value, lookup):
    """Classify one submitted token. lookup(digest) -> row state dict or None."""
    info = shape(value)
    if info is None:
        return 'missing_token', info
    if info['looks_redacted'] or info['length'] <= 8 or not (info['mail_prefix'] or info['batch_prefix']):
        # The recorded value cannot be a real token: prove it before blaming the gateway.
        return 'redacted_or_malformed_placeholder', info
    row = lookup(digest(value))
    if row is None:
        return 'no_matching_issued_token', info
    if row.get('state') == 'pending' and not row.get('expired'):
        return 'matches_pending_row_check_permission_or_claim', info
    return 'matches_issued_row_' + str(row.get('state') or 'unknown'), info


def load_transcript(path, date, limit=20000):
    """Yield submitted confirmation tokens from an OpenClaw transcript (read-only)."""
    if not path:
        return []
    p = Path(path).resolve()
    if not p.is_file():
        raise SystemExit('Transcript not found: %s' % p)
    start = datetime.fromisoformat(date).replace(tzinfo=timezone.utc).timestamp()
    conn = sqlite3.connect(p.as_uri() + '?mode=ro', uri=True, timeout=5)
    conn.execute('PRAGMA query_only=ON')
    out = []
    try:
        rows = conn.execute('''SELECT session_id,seq,event_json,created_at FROM transcript_events
            WHERE (created_at>=? AND created_at<?) OR (created_at>=? AND created_at<?)
            ORDER BY created_at,seq LIMIT ?''', (start, start + 86400, start * 1000, (start + 86400) * 1000, limit))
        for session, seq, raw, moment in rows:
            for token in tokens_in(raw):
                out.append({'session_tag': tag(session), 'seq': seq, 'token': token,
                            'time_utc': datetime.fromtimestamp(moment / 1000 if moment > 1e11 else moment, timezone.utc).isoformat()})
    finally:
        conn.close()
    return out


def tokens_in(raw):
    """Return every confirmation_token value in one transcript event; never other content."""
    found = []
    try:
        event = json.loads(raw)
    except (ValueError, TypeError):
        return found
    stack = [event]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            for key, value in item.items():
                if key == 'confirmation_token' and isinstance(value, str):
                    found.append(value)
                elif isinstance(value, (dict, list)):
                    stack.append(value)
        elif isinstance(item, list):
            stack.extend(item)
    return found


def server_lookup(enabled=True):
    """Read-only lookup of issued token hashes. Optional: transcript-only runs still work."""
    if not enabled:
        return lambda value: None, 'disabled'
    try:
        import psycopg
        from app.db import DB_CONFIG
        conn = psycopg.connect(**DB_CONFIG)
    except Exception as exc:
        return lambda value: None, 'database_unavailable:%s' % type(exc).__name__
    conn.read_only = True
    conn.autocommit = True

    def lookup(value):
        with conn.cursor() as cur:
            cur.execute('''SELECT state, actor_userid, mailbox, expires_at <= NOW() AS expired
                FROM mail_pilot_actions WHERE token_hash=%s LIMIT 1''', (value,))
            row = cur.fetchone()
            if not row:
                cur.execute('''SELECT b.state, b.actor_userid, b.mailbox, b.expires_at <= NOW() AS expired
                    FROM mail_batches b WHERE b.confirmation=%s LIMIT 1''', (value,))
                row = cur.fetchone()
        if not row:
            return None
        return {'state': row[0], 'actor': row[1], 'mailbox': row[2], 'expired': bool(row[3])}

    return lookup, 'connected'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--database', default='/root/openclaw-data/agents/wecom-crm-production/agent/openclaw-agent.sqlite')
    parser.add_argument('--date', default='2026-10-23')
    parser.add_argument('--no-server-lookup', action='store_true',
                        help='只分析会话记录，不查询后端数据库（分类中不含已签发状态）。')
    parser.add_argument('--token', help='只分析这一个已提交的凭证值（仍不打印原文）。')
    args = parser.parse_args()
    lookup, source = server_lookup(enabled=not args.no_server_lookup)
    records = []
    if args.token:
        records = [{'session_tag': None, 'seq': None, 'token': args.token, 'time_utc': None}]
    else:
        records = load_transcript(args.database, args.date)
    summary = {}
    for item in records:
        category, info = classify(item['token'], lookup)
        row = lookup(digest(item['token'])) if source == 'connected' else None
        summary[category] = summary.get(category, 0) + 1
        print(json.dumps({
            'session_tag': item['session_tag'], 'seq': item['seq'], 'time_utc': item['time_utc'],
            'category': category, 'token_shape': info, 'token_tag': tag(item['token']),
            'issued_row': ({'state': row['state'], 'actor': row['actor'], 'mailbox': row['mailbox'], 'expired': row['expired']} if row else None),
        }, ensure_ascii=False))
    print(json.dumps({'records': len(records), 'summary': summary, 'server_lookup': source,
        'read_only': True, 'actions_taken': 'none: 未删除、未取消、未重试任何待处理记录',
        'note': '分类只依据长度/前缀/哈希与已签发记录；不输出凭证原文。'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
