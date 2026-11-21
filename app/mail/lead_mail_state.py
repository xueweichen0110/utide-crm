"""Reconcile lead mail state from exact PG evidence, without model calls."""
from collections import defaultdict

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.access_control import load_principal
from app.db import get_connection
from app.mail.accounts import authorize_mail
from app.mail.business_screening import (
    excluded_actor, is_external, projection_header_allowed,
    recipient_addresses, sent_for_followup,
)
from app.mail.threading import plan_thread_rows


def address(value):
    return str(value or '').strip().lower()


def contact_matches(cur, addresses):
    cur.execute("""
        SELECT l.id AS lead_id, lower(btrim(l.contact_email)) AS email,
               NULL::text AS contact_id
        FROM lead_screening_results l
        WHERE lower(btrim(l.contact_email)) = ANY(%s)
        UNION
        SELECT l.id, lower(btrim(c->>'email')), c->>'contact_id'
        FROM mail_import_rows r JOIN mail_import_batches b USING (batch_code)
        JOIN lead_screening_results l ON l.id::text = r.payload->>'screening_result_id'
        CROSS JOIN LATERAL jsonb_array_elements(CASE
            WHEN jsonb_typeof(r.payload->'contacts')='array'
            THEN r.payload->'contacts' ELSE '[]'::jsonb END) c
        WHERE r.kind='main' AND r.state='created'
          AND b.plan->>'target_kind'='ai_lead' AND b.state IN ('imported','partially_failed')
          AND lower(btrim(c->>'email'))=ANY(%s)
    """, (sorted(addresses), sorted(addresses)))
    results = defaultdict(set)
    for item in cur.fetchall():
        results[(item['lead_id'], item['email'])].add(item['contact_id'])
    return results


def unique_contact(matches):
    if len(matches) != 1:
        return None
    (lead_id, email), identifiers = next(iter(matches.items()))
    identifiers = identifiers - {None}
    if len(identifiers) > 1:
        return None
    return lead_id, email, next(iter(identifiers), None)


def reply_anchor(row, by_message, mailbox):
    sender = address(row.get('sender_email'))
    if (row.get('direction') != 'inbound' or not row.get('received_at')
            or row.get('event_kind') not in ('reply_unreviewed', 'human_reply')
            or not projection_header_allowed(row) or not is_external(sender, mailbox)):
        return None
    matches = [
        sent for ref in set(row.get('refs') or []) for sent in by_message.get(ref, ())
        if sent['sent_at'] <= row['received_at'] and sender in recipient_addresses(sent)
    ]
    # References can name multiple messages. Refuse a conflicting identity.
    if any(sent.get('customer_id') or sent.get('business_lead_id') for sent in matches):
        return None
    matches = [sent for sent in matches if sent.get('lead_id')]
    if len({sent['lead_id'] for sent in matches}) != 1:
        return None
    return max(matches, key=lambda sent: (sent['sent_at'], sent['id']))


def require_mailbox(actor, mailbox):
    principal = load_principal(actor)
    if authorize_mail(actor, 'read', principal) != mailbox:
        raise ValueError('mailbox_changed')
    return principal


def update_link(cur, row, lead, email, contact_id, basis, anchor=None):
    existing = (row.get('raw_data') or {}).get('mail_lead_link') or {}
    if row.get('lead_id') not in (None, lead['id']):
        return False
    if (existing.get('lead_id') not in (None, lead['id'])
            or address(existing.get('matched_address')) not in ('', email)
            or (existing.get('contact_id') and contact_id and existing['contact_id'] != contact_id)):
        return False
    payload = {**existing, 'lead_id': lead['id'], 'screening_id': lead['screening_id'],
               'matched_address': email, 'mail_id': row['id']}
    payload.setdefault('basis', basis)
    if contact_id:
        payload['contact_id'] = contact_id
    if anchor:
        payload.setdefault('source_mail_id', anchor)
    if existing != payload or row.get('lead_id') is None:
        cur.execute("""UPDATE customer_email_interactions
            SET lead_id=%s, match_status='auto_confirmed',
                raw_data=jsonb_set(COALESCE(raw_data,'{}'::jsonb),'{mail_lead_link}',%s),
                updated_at=now()
            WHERE id=%s AND actor_userid=%s AND mailbox=%s
              AND lead_id IS NOT DISTINCT FROM %s
              AND customer_id IS NULL AND business_lead_id IS NULL""",
            (lead['id'], Jsonb(payload), row['id'], row['actor_userid'], row['mailbox'], row.get('lead_id')))
        if cur.rowcount != 1:
            raise ValueError('mail_link_changed')
    row['lead_id'] = lead['id']
    row['raw_data'] = {**(row.get('raw_data') or {}), 'mail_lead_link': payload}
    return True


def fill_thread_ids(cur, rows, selected):
    by_lead = defaultdict(list)
    for row in rows:
        by_lead[row['lead_id']].append(row)
    for group in by_lead.values():
        plans = plan_thread_rows(group)
        for row in group:
            thread_id, _ = plans[row['id']]
            if (not thread_id or row.get('thread_id')
                    or (selected is not None and row['id'] not in selected)):
                continue
            cur.execute("""UPDATE customer_email_interactions SET thread_id=%s
                WHERE id=%s AND actor_userid=%s AND mailbox=%s
                  AND lead_id=%s AND thread_id IS NULL""",
                (thread_id, row['id'], row['actor_userid'], row['mailbox'], row['lead_id']))


def reconcile(actor, mailbox, ids=None):
    """Return eligible lead IDs on every pass so failed projections can resume."""
    empty = {'state': 'completed', 'lead_ids': [], 'changed_lead_ids': []}
    if excluded_actor(actor):
        return empty
    principal = require_mailbox(actor, mailbox)
    if not (principal.all('ai_crm', 'write') or ('ai_crm', 'write_own') in principal.permissions):
        return empty
    selected = set(ids) if ids is not None else None
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        # Keep the read/write snapshot private to this actor and mailbox.
        cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',
                    ('lead-mail:' + actor + ':' + mailbox,))
        principal = require_mailbox(actor, mailbox)
        if not (principal.all('ai_crm', 'write') or ('ai_crm', 'write_own') in principal.permissions):
            return empty
        cur.execute("""SELECT id,actor_userid,mailbox,lead_id,customer_id,business_lead_id,
                direction,event_kind,sent_at,received_at,message_id,thread_id,refs,sender_email,
                recipient_emails, jsonb_build_object(
                    'mail_classification', raw_data->'mail_classification',
                    'mail_lead_link', raw_data->'mail_lead_link') AS raw_data
            FROM customer_email_interactions
            WHERE actor_userid=%s AND mailbox=%s ORDER BY id FOR UPDATE""", (actor, mailbox))
        rows = cur.fetchall()
        sent = [row for row in rows if sent_for_followup(row, mailbox)]
        addresses = {email for row in sent for email in recipient_addresses(row)
                     if is_external(email, mailbox)}
        known = contact_matches(cur, addresses) if addresses else {}
        by_address = defaultdict(dict)
        for key, contact_ids in known.items():
            by_address[key[1]][key] = contact_ids
        lead_ids = sorted({lead for lead, _ in known} | {row['lead_id'] for row in rows if row['lead_id']})
        cur.execute("""SELECT l.id,l.screening_id,l.outreach_status,l.email_reply_status,
                l.contacted_at,l.last_email_sent_at,l.responded_at,
                l.outreach_owner_userid,
                EXISTS (SELECT 1 FROM mail_import_rows r JOIN mail_import_batches b USING (batch_code)
                    WHERE r.payload->>'screening_result_id'=l.id::text AND r.kind='main'
                      AND r.state='created' AND b.actor_userid=%s
                      AND b.plan->>'target_kind'='ai_lead'
                      AND b.state IN ('imported','partially_failed')) AS created_by_actor
            FROM lead_screening_results l WHERE l.id=ANY(%s) ORDER BY l.id FOR UPDATE""",
            (actor, lead_ids))
        leads = {lead['id']: lead for lead in cur.fetchall()
                 if principal.all('ai_crm', 'write') or lead['outreach_owner_userid'] == actor
                 or (lead['outreach_owner_userid'] is None and lead['created_by_actor'])}
        by_message = defaultdict(list)
        send_times, reply_times = defaultdict(list), defaultdict(list)
        eligible = set()
        linked_mail = []
        for row in sent:
            if row.get('customer_id') or row.get('business_lead_id'):
                continue
            current = row.get('lead_id')
            if current is not None and current not in leads:
                continue
            matches = {key: value for email in recipient_addresses(row)
                       for key, value in by_address[email].items()
                       if current is None or key[0] == current}
            match = unique_contact(matches)
            if match and match[0] in leads and (selected is None or row['id'] in selected):
                lead_id, email, contact_id = match
                update_link(cur, row, leads[lead_id], email, contact_id, 'exact_external_recipient')
            if row.get('lead_id') in leads:
                linked_mail.append(row)
                send_times[row['lead_id']].append(row['sent_at'])
                if selected is None or row['id'] in selected:
                    eligible.add(row['lead_id'])
            if row.get('message_id'):
                by_message[row['message_id']].append(row)
        for row in rows:
            if row.get('customer_id') or row.get('business_lead_id'):
                continue
            anchor = reply_anchor(row, by_message, mailbox)
            if not anchor or anchor['lead_id'] not in leads:
                continue
            lead_id, email = anchor['lead_id'], address(row['sender_email'])
            if row.get('lead_id') not in (None, lead_id):
                continue
            evidence = (anchor.get('raw_data') or {}).get('mail_lead_link') or {}
            if address(evidence.get('matched_address')) == email:
                contact_id = evidence.get('contact_id')
            else:
                match = unique_contact({(lead_id, email): known[(lead_id, email)]}
                                       if (lead_id, email) in known else {})
                if not match:
                    continue
                contact_id = match[2]
            if selected is None or row['id'] in selected:
                if not update_link(cur, row, leads[lead_id], email, contact_id,
                                   'exact_reply_reference_and_original_recipient', anchor['id']):
                    continue
                eligible.add(lead_id)
            if row.get('lead_id') == lead_id:
                linked_mail.append(row)
                reply_times[lead_id].append(row['received_at'])
        fill_thread_ids(cur, linked_mail, selected)
        changed = []
        for identifier in sorted(eligible):
            if not send_times[identifier]:
                continue
            lead = leads[identifier]
            replies = reply_times[identifier]
            outreach = 'replied' if replies or lead['outreach_status'] == 'replied' else 'contacted'
            reply = lead['email_reply_status']
            if replies and reply not in ('positive', 'negative', 'human_reply'):
                reply = 'human_reply'
            elif not replies and reply in (None, '', 'unknown'):
                reply = 'awaiting'
            first = min(filter(None, [lead['contacted_at'], *send_times[identifier]]))
            last = max(filter(None, [lead['last_email_sent_at'], *send_times[identifier]]))
            responses = list(filter(None, [lead['responded_at'], *replies]))
            responded = max(responses) if responses else None
            new = outreach, first, last, reply, responded
            old = tuple(lead[k] for k in ('outreach_status','contacted_at','last_email_sent_at',
                                         'email_reply_status','responded_at'))
            if new != old:
                cur.execute("""UPDATE lead_screening_results
                    SET outreach_status=%s,contacted_at=%s,last_email_sent_at=%s,
                        email_reply_status=%s,responded_at=%s,updated_at=now()
                    WHERE id=%s""", (*new, identifier))
                changed.append(identifier)
    return {'state': 'completed', 'lead_ids': sorted(eligible), 'changed_lead_ids': changed}
