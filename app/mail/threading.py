"""Deterministic mail thread grouping. No model, no network, no new table.

thread_id identifies one conversation (a set of replies). It never replaces
lead_id: one customer may own several threads, and every thread still points
at the same lead.
"""
import hashlib
import re

_PREFIX = re.compile(
    r'^\s*(?:(?:re|fw|fwd|aw|sv)\s*[:：]\s*|(?:回复|答复|转发)\s*[:：]\s*)+',
    re.I)


def normalize_subject(value):
    """Strip repeated reply/forward prefixes; casefold for stable grouping."""
    text = str(value or '')
    previous = None
    while previous != text:
        previous = text
        text = _PREFIX.sub('', text)
    return re.sub(r'\s+', ' ', text).strip().casefold()


def domains(values):
    out = set()
    for value in values or ():
        text = str(value or '').strip().lower()
        if '@' not in text:
            continue
        domain = text.rsplit('@', 1)[1].strip('.')
        if domain:
            out.add(domain)
    return out


def digest(key):
    return 'th-' + hashlib.sha256(str(key).encode('utf-8')).hexdigest()[:16]


def compute(message_id, refs, subject, addresses, known=None):
    """Return (thread_id, basis). Same input always yields the same value.

    Order matters and is deliberate:
    1. A reference to a message we already grouped inherits that thread.
    2. Otherwise the oldest reference becomes the thread root.
    3. Without references, subject plus a single counterpart domain groups
       a follow-up that lost its headers.
    4. A lone message is its own thread root.
    """
    known = known or {}
    chain = [str(item).strip() for item in (refs or ()) if str(item or '').strip()]
    for item in chain:
        if item in known and known[item]:
            return known[item], 'inherited'
    if chain:
        return digest('root:' + chain[0]), 'references_root'
    seen = domains(addresses)
    topic = normalize_subject(subject)
    if topic and len(seen) == 1:
        return digest('subject:' + topic + '|' + next(iter(seen))), 'subject_domain'
    if message_id:
        return digest('message:' + str(message_id).strip()), 'self'
    return None, 'missing_identity'


def plan_thread_rows(rows, known=None):
    """Resolve rows from a single mailbox before writing any of them."""
    known = dict(known or {})
    pending = {row['id']: row for row in rows}
    results = {}
    while pending:
        unresolved = {row.get('message_id') for row in pending.values() if not row.get('thread_id')}
        ready = []
        for identifier, row in pending.items():
            refs = [ref for ref in (row.get('refs') or []) if ref]
            if any(ref in unresolved and ref not in known for ref in refs):
                continue
            inherited = {known[ref] for ref in refs if known.get(ref)}
            current = row.get('thread_id')
            if known.get(row.get('message_id')):
                inherited.add(known[row['message_id']])
            if current:
                inherited.add(current)
            if len(inherited) > 1:
                results[identifier] = (None, 'conflict')
            elif inherited:
                results[identifier] = (next(iter(inherited)), 'inherited' if not current else 'existing')
            else:
                results[identifier] = compute(row.get('message_id'), refs, '', (), known)
            thread, _ = results[identifier]
            if thread and row.get('message_id'):
                known[row['message_id']] = thread
            ready.append(identifier)
        if not ready:
            results.update({identifier: (None, 'conflict') for identifier in pending})
            break
        for identifier in ready:
            del pending[identifier]
    return results
