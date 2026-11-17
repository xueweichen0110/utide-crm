import copy, hashlib, json
from datetime import datetime, timezone

VERSION = 'identity-evidence-20261117-r1'

def evidence_key(company, documents):
    return hashlib.sha256(json.dumps([company, documents], ensure_ascii=False, sort_keys=True).encode()).hexdigest()

def reconcile_identity(company, raw, documents, snapshot=None):
    """Reuse only exact frozen evidence, never override contrary/conflicting output."""
    output = copy.deepcopy(raw)
    identity = output.get('identity', {})
    index = {d['id']: d.get('text', '') for d in documents}
    def valid(field):
        refs = field.get('evidence', [])
        return bool(refs) and all(isinstance(r, dict) and isinstance(r.get('quote'), str) and r['quote'] and r['quote'] in index.get(r.get('doc_id'), '') for r in refs)
    key = evidence_key(company, documents)
    audit = {'action': 'no_reuse', 'reason': 'no_valid_snapshot'}
    if identity.get('state') == '确认符合' and valid(identity):
        snapshot = {'version': VERSION, 'company': company, 'evidence_key': key,
                    'identity': copy.deepcopy(identity), 'verified_at': datetime.now(timezone.utc).isoformat()}
        audit = {'action': 'recorded', 'reason': 'current_evidenced_confirmation'}
    elif snapshot:
        if snapshot.get('company') != company or snapshot.get('evidence_key') != key:
            audit = {'action': 'review_required', 'reason': 'company_or_evidence_changed'}
        elif identity.get('state') in {'矛盾', '确认不符合'}:
            audit = {'action': 'review_required', 'reason': 'current_conflict_or_counterevidence'}
        elif identity.get('state') == '未知' and identity.get('evidence'):
            audit = {'action': 'review_required', 'reason': 'unknown_with_evidence_requires_review'}
        elif identity.get('state') == '未知' and snapshot.get('identity', {}).get('state') == '确认符合' and valid(snapshot['identity']):
            output['identity'] = copy.deepcopy(snapshot['identity'])
            audit = {'action': 'reused', 'reason': 'same_frozen_evidence_omission', 'verified_at': snapshot.get('verified_at')}
    return output, snapshot, audit
