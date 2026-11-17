"""Side-channel guards. Facts are supplied by callers; no I/O or clock reads."""

TRANSITIONS = {
    'company.run': [('state', 'in', ('queued', 'running'))],
    'research.review': [('phase', 'eq', 'awaiting_review'), ('round_matches', 'eq', True)],
    'mail_batch.resume': [('state', 'eq', 'saving')],
    'mail_batch.generate': [('state', 'ne', 'saving')],
    'mail_batch.edit_saved': [('state', 'not_in', ('generating', 'saving')), ('version_matches', 'eq', True)],
    'mail_batch.review': [('state', 'ne', 'saving')],
    'mail_batch.save': [('state', 'eq', 'saving')],
    'crm_batch.resume': [('state', 'eq', 'approved')],
    'send_batch.run': [('state', 'eq', 'queued')],
    'send.execute_prepared': [('state', 'eq', 'preview')],
}


def check_transition(current_facts, target_state):
    """Check a namespaced action gate, not the entire business operation."""
    if target_state not in TRANSITIONS:
        return {'allowed': False, 'missing': ['unknown_transition']}
    missing = []
    for field, operator, expected in TRANSITIONS[target_state]:
        if field not in current_facts:
            missing.append({'fact': field, 'reason': 'absent'})
            continue
        actual = current_facts[field]
        matches = {
            'eq': lambda: actual == expected,
            'ne': lambda: actual != expected,
            'in': lambda: actual in expected,
            'not_in': lambda: actual not in expected,
        }[operator]()
        if not matches:
            missing.append({'fact': field, 'operator': operator, 'expected': expected})
    return {'allowed': not missing, 'missing': missing}
