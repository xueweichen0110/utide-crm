"""Sync one confirmed AI lead to the new sheet, one row per contact.

PG keeps one company row in lead_screening_results; contact details live in the
existing mail_import_rows.payload. The new sheet may show a company on several
rows (one per contact). The per-target record ids live in
payload.sync_targets and never reuse the legacy wecom_record_id.

No new table, no automatic retry for attempt_started/outcome_unknown.
"""
import hashlib
import json
from datetime import datetime, timezone

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.db import get_connection
from app.mappings.ai_leads import FIELDS, encode_cells, target as mapping_target
from app.wecom_client import send_add_record, send_update_record

BATCH_STATES = ('imported', 'partially_failed')


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True,
                                     ensure_ascii=False, default=str).encode()).hexdigest()


def decide(journal, payload_hash):
    if not journal:
        return 'create'
    if journal.get('state') == 'submitted_unverified' and journal.get('record_id'):
        return 'unchanged' if journal.get('payload_hash') == payload_hash else 'update'
    return 'blocked_uncertain'


def contact_rows(lead, payload=None):
    """All contacts from the confirmed import payload; main columns are fallback."""
    contacts, seen = [], set()
    raw = (payload or {}).get('contacts')
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = str(item.get('name') or item.get('contact_name') or '').strip()
            email = str(item.get('email') or '').strip().lower()
            phone = str(item.get('phone') or '').strip()
            if not (name or email or phone):
                continue
            key = ('email', email) if email else ('person', name, phone)
            if key in seen:
                continue
            seen.add(key)
            contacts.append({'name': name, 'email': email, 'phone': phone,
                             'contact_id': item.get('contact_id'), 'title': str(item.get('title') or '').strip()})
    if not contacts:
        name = str(lead.get('contact_name') or '').strip()
        email = str(lead.get('contact_email') or '').strip().lower()
        phone = str(lead.get('contact_phone') or '').strip()
        if name or email or phone:
            contacts.append({'name': name, 'email': email, 'phone': phone,
                             'title': str(lead.get('contact_title') or '').strip()})
    primary = (payload or {}).get('primary_contact') or {}
    primary_email = str(primary.get('email') or '').strip().lower()
    if primary_email:
        contacts.sort(key=lambda item: item['email'] != primary_email)
    return contacts


def row_key(values):
    email = str(values.get('contact_email') or '').strip().lower()
    if email:
        return 'contact:' + email
    name = str(values.get('contact_name') or '').strip()
    phone = str(values.get('contact_phone') or '').strip()
    if name or phone:
        return 'contact:' + name + '|' + phone
    return 'company'


def build_rows(lead, payload=None):
    contact_fields = {'contact_name', 'contact_email', 'contact_phone',
                      'contact_title', 'contact_whatsapp', 'linkedin_url'}
    base = {
        **{field: lead[field] for field in FIELDS.keys() - contact_fields
           if lead.get(field) not in (None, '', [], {})},
        'screening_id': lead['screening_id'],
        'company_name': lead['company_name'],
        'source': (lead.get('source') or (payload or {}).get('source') or '').strip(),
        'ai_screening_status': lead.get('ai_screening_status') or 'pending',
    }
    website = ((payload or {}).get('company_evidence') or {}).get('website')
    if website:
        base.setdefault('company_website', website)
    contacts = contact_rows(lead, payload)
    rows = []
    for contact in contacts or [None]:
        values = dict(base)
        if contact:
            if contact['name']:
                values['contact_name'] = contact['name']
            if contact['email']:
                values['contact_email'] = contact['email']
            if contact['phone']:
                values['contact_phone'] = contact['phone']
            if contact.get('title'):
                values['contact_title'] = contact['title']
            if contact['email'] and contact['email'] == str(lead.get('contact_email') or '').strip().lower():
                for field in ('contact_whatsapp', 'linkedin_url'):
                    if lead.get(field):
                        values[field] = lead[field]
        identifier = contact.get('contact_id') if contact else None
        key = 'contact-id:' + str(identifier) if identifier else row_key(values)
        rows.append((key, values))
    return dict(rows)


def load_trace(cur, identifier, lock=False):
    cur.execute('SELECT * FROM lead_screening_results WHERE id=%s', (identifier,))
    lead = cur.fetchone()
    if not lead:
        raise ValueError('未找到该AI线索；未同步')
    cur.execute('''SELECT ir.id AS import_row_id,ib.batch_code,ib.actor_userid,ib.state,
        ib.plan,ir.payload
        FROM mail_import_rows ir JOIN mail_import_batches ib ON ib.batch_code=ir.batch_code
        WHERE ir.payload->>'screening_result_id'=%s AND ir.kind='main' AND ir.state='created'
        ORDER BY ir.id''' + (' FOR UPDATE OF ir' if lock else ''), (str(identifier),))
    traces = [dict(row) for row in cur.fetchall()]
    if len(traces) != 1:
        raise ValueError('该线索缺少唯一确认批次或存在多条主记录；未同步')
    trace = traces[0]
    if (trace.get('plan') or {}).get('target_kind') != 'ai_lead' or trace['state'] not in BATCH_STATES:
        raise ValueError('该线索不是已确认的AI线索导入批次；未同步')
    return dict(lead), trace


def save_journal(cur, import_row_id, fingerprint, rows_state):
    """Per-row target journal inside the existing import row; no new table."""
    cur.execute('''UPDATE mail_import_rows
        SET payload=jsonb_set(COALESCE(payload,'{}'::jsonb),'{sync_targets}',
            COALESCE(payload->'sync_targets','{}'::jsonb)
            || jsonb_build_object(%s::text,jsonb_build_object('rows',%s::jsonb))),
            updated_at=NOW()
        WHERE id=%s''', (fingerprint, Jsonb(rows_state), import_row_id))
    if cur.rowcount != 1:
        raise ValueError('导入逐行记录已变化；journal未保存')


def run_one(actor, identifier, apply=False, *, existing_only=False):
    cfg = mapping_target()
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            if not apply:
                cur.execute('SET TRANSACTION READ ONLY')
            lead, trace = load_trace(cur, identifier, lock=apply)
            if trace['actor_userid'] != actor:
                raise ValueError('操作者与原确认批次不一致；未同步')
            payload = trace.get('payload') or {}
            values_by_key = build_rows(lead, payload)
            cells_by_key = {key: encode_cells(values) for key, values in values_by_key.items()}
            fingerprints = {key: digest(cells) for key, cells in cells_by_key.items()}
            journal = ((payload.get('sync_targets') or {}).get(cfg['fingerprint']) or {})
            journal_rows = dict(journal.get('rows') or {})
            todos = {key: decide(journal_rows.get(key), fingerprints[key]) for key in values_by_key}
            report = {'screening_result_id': identifier, 'screening_id': lead['screening_id'],
                      'company_name': lead['company_name'], 'actor': actor,
                      'target_fingerprint': cfg['fingerprint'],
                      'mode': 'apply' if apply else 'check',
                      'rows': [{'row_key': key, 'todo': ('awaiting_initial_sync'
                                if existing_only and todos[key] == 'create' else todos[key]),
                                'values': values_by_key[key]} for key in values_by_key]}
            if not apply:
                report['state'] = ('blocked' if 'blocked_uncertain' in todos.values()
                                   else 'check')
                return report
            if 'blocked_uncertain' in todos.values():
                report['state'] = 'blocked_uncertain'
                return report
            allowed = ('update',) if existing_only else ('create', 'update')
            actions = {key: todo for key, todo in todos.items() if todo in allowed}
            if not actions:
                report['state'] = ('awaiting_initial_sync'
                                   if existing_only and 'create' in todos.values() else 'unchanged')
                return report
            attempt_at = datetime.now(timezone.utc).isoformat()
            for key in actions:
                journal_rows[key] = {
                    'state': 'attempt_started',
                    'record_id': (journal_rows.get(key) or {}).get('record_id'),
                    'payload_hash': fingerprints[key], 'attempt_at': attempt_at,
                    'confirmed_at': None, 'error_type': None}
            save_journal(cur, trace['import_row_id'], cfg['fingerprint'], journal_rows)
        conn.commit()
        outcomes = {}
        for key, todo in actions.items():
            previous = (journal_rows.get(key) or {}).get('record_id')
            record_id, state, error_type = previous, 'submitted_unverified', None
            try:
                if todo == 'create':
                    record_id = send_add_record(cfg['webhook'], cells_by_key[key])
                    if not record_id:
                        raise ValueError('missing record acknowledgment')
                else:
                    send_update_record(cfg['webhook'], record_id, cells_by_key[key])
            except Exception as error:
                state, error_type = 'outcome_unknown', type(error).__name__
            outcomes[key] = {'state': state, 'record_id': record_id,
                             'error_type': error_type}
        with conn.transaction():
            with conn.cursor(row_factory=dict_row) as cur:
                lead_now, trace_now = load_trace(cur, identifier, lock=True)
                current = build_rows(lead_now, trace_now.get('payload') or {})
                current_fingerprints = {key: digest(encode_cells(values))
                                        for key, values in current.items()}
                if current_fingerprints != fingerprints:
                    raise ValueError('object changed after attempt; journal stays attempt_started')
                for key, outcome in outcomes.items():
                    journal_rows[key] = {
                        'state': outcome['state'], 'record_id': outcome['record_id'],
                        'payload_hash': fingerprints[key], 'attempt_at': attempt_at,
                        'confirmed_at': (datetime.now(timezone.utc).isoformat()
                                         if outcome['state'] == 'submitted_unverified' else None),
                        'error_type': outcome['error_type']}
                save_journal(cur, trace_now['import_row_id'], cfg['fingerprint'], journal_rows)
        conn.commit()
        report['rows'] = [{**item, **outcomes.get(item['row_key'], {
            'state': 'awaiting_initial_sync' if item['todo'] == 'awaiting_initial_sync' else 'unchanged'})}
                          for item in report['rows']]
        report['state'] = ('completed_with_errors'
                           if any(item.get('state') == 'outcome_unknown'
                                  for item in report['rows']) else 'completed')
        return report
