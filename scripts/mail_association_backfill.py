"""Preview or fill only established lead/contact links in existing mail sheet rows."""
import argparse
import json
import time
from collections import Counter

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.access_control import load_principal
from app.db import get_connection
from app.mail.accounts import account_configs, authorize_mail
from app.mail.addresses import address_roles
from app.mail.business_screening import projection_gate
from app.mail.lead_link import candidates, choose_link, external_addresses, lead_sheet_record_id, visible_lead
from app.mail.webhook_sync import KEY, LOCK_KEY, config, storage
from app.mappings.ai_leads import target
from app.screening.ai_lead_sync import contact_rows
from app.wecom_client import send_update_record

CONTACT = 'fCZyJZ'
RELATION = 'ftcpaA'
MAIL_TARGET = 'b3976e21f2866e112b11c00c45093a1061c79f9aa0314b24a57964ad8f1dca9c'
LEAD_TARGET = '5a16c5c00185783970f2c2e55fb7f29ee00b1a2ece8f6ca447e668b863e0a92f'


def resolve(cur, row, principal, mailbox, *, pg_only=False):
    if not projection_gate(cur, row, principal.userid, mailbox):
        return 'filtered', None, None
    addresses = external_addresses(row, mailbox)
    if not address_roles(row)[2]:
        return 'address_headers_missing_or_invalid', None, None
    if not addresses:
        return 'no_external_to', None, None
    if len(addresses) > 1:
        return 'multiple_external_to', None, None
    email, thread = candidates(cur, principal, row, mailbox)
    result = choose_link(email, thread)
    saved = (row.get('raw_data') or {}).get('mail_lead_link') or {}
    if result['state'] == 'unmatched' and row['lead_id'] and saved.get('lead_id') == row['lead_id']:
        if saved.get('matched_address') == addresses[0]:
            result = {'state': 'matched', 'lead_id': row['lead_id'], 'basis': ['saved_pg_link']}
    if result['state'] != 'matched':
        return result['state'], None, None
    lead_id = result['lead_id']
    if row['lead_id'] and row['lead_id'] != lead_id:
        return 'pg_association_conflict', None, None
    lead = visible_lead(cur, principal, lead_id)
    if not lead:
        return 'lead_not_visible', None, None
    link = {'lead_id': lead_id, 'screening_id': lead['screening_id'],
            'matched_address': addresses[0], 'basis': result['basis']}
    if pg_only:
        return 'pg_already_linked' if row['lead_id'] else 'pg_link_ready', None, link
    cur.execute("""SELECT r.payload FROM mail_import_rows r
        JOIN mail_import_batches b USING (batch_code)
        WHERE r.kind='main' AND r.state='created'
          AND b.plan->>'target_kind'='ai_lead'
          AND b.state IN ('imported','partially_failed')
          AND r.payload->>'screening_result_id'=%s""", (str(lead_id),))
    imports = cur.fetchall()
    if len(imports) != 1:
        return 'lead_binding_needs_review', None, None
    contacts = [c for c in contact_rows(lead, imports[0]['payload']) if c.get('email') == addresses[0]]
    if len(contacts) > 1:
        return 'contact_conflict', None, None
    if contacts and contacts[0].get('contact_id'):
        link['contact_id'] = contacts[0]['contact_id']
    raw = {**(row.get('raw_data') or {}), 'mail_lead_link': link}
    record_id = lead_sheet_record_id(cur, lead_id, {**row, 'raw_data': raw})
    if not record_id:
        return 'lead_binding_missing', None, None
    desired = {RELATION: [{'record_id': record_id}]}
    if contacts:
        contact = contacts[0]
        desired[CONTACT] = (f"{contact['name']} ({contact['email']})"
                            if contact.get('name') else contact['email'])
    return 'matched', desired, link


def verify_headers(row, actor):
    from app.mail.pilot import connect_mailbox, quote_folder
    from scripts.refetch_mail_headers_20261119 import clean_mid, parse_headers, search_uid

    message_id = clean_mid(row.get('message_id'))
    if not message_id:
        return row, {'state': 'invalid_stored_message_id', 'folders': []}
    folder = account_configs()[actor].get('sent_folder', 'Sent Messages')
    folders = list(dict.fromkeys(
        name for name in (row.get('folder'), folder, 'Sent Messages') if name
    ))
    checked = []
    box, _ = connect_mailbox(actor)
    try:
        for name in folders:
            status, _ = box.select(quote_folder(name), readonly=True)
            if status != 'OK':
                checked.append({'folder': name, 'state': 'select_failed'})
                continue
            uid = search_uid(box, message_id)
            if not uid:
                checked.append({'folder': name, 'state': 'message_not_found'})
                continue
            checked.append({'folder': name, 'state': 'message_found'})
            status, data = box.uid('FETCH', uid, '(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID TO CC FROM)])')
            raw = next((part[1] for part in data or [] if isinstance(part, tuple) and part[1]), None)
            if status != 'OK' or not raw:
                return row, {'state': 'headers_fetch_failed', 'folders': checked}
            headers = parse_headers(raw)
            if headers['message_id'] != message_id:
                return row, {'state': 'message_id_mismatch', 'folders': checked}
            if not headers['from']:
                return row, {'state': 'missing_from_header', 'folders': checked}
            metadata = {**(row.get('raw_data') or {}), 'address_headers_v1': {
                'to': headers['to'], 'cc': headers['cc'],
            }}
            verified_row = {**row, 'raw_data': metadata}
            return verified_row, {'state': 'headers_verified', 'folders': checked,
                                  'external_to_count': len(external_addresses(verified_row, row['mailbox']))}
        state = ('message_not_found' if any(item['state'] == 'message_not_found' for item in checked)
                 else 'no_sent_folder_access')
        return row, {'state': state, 'folders': checked}
    finally:
        try:
            box.logout()
        except OSError:
            pass


def confirmed_first_touch_row(row):
    if address_roles(row)[2] or row.get('refs'):
        return row
    addresses = row.get('recipient_emails') or []
    if len(addresses) != 1 or not isinstance(addresses[0], str):
        return row
    address = addresses[0].strip().lower()
    local, sep, domain = address.rpartition('@')
    mailbox_domain = (row.get('mailbox') or '').lower().rpartition('@')[2]
    if (not sep or not local or '.' not in domain or domain == mailbox_domain
            or any(c.isspace() or c in '<>,;' for c in address)
            or address.count('@') != 1
            or address == (row.get('sender_email') or '').strip().lower()):
        return row
    return {**row, 'raw_data': {**(row.get('raw_data') or {}),
             'address_headers_v1': {'to': [address], 'cc': []}}}


def persist_link(cur, row, actor, mailbox, link):
    cur.execute("""UPDATE customer_email_interactions
        SET lead_id=%s, match_status='matched',
            raw_data=jsonb_set(coalesce(raw_data,'{}'::jsonb),'{mail_lead_link}',%s)
        WHERE id=%s AND actor_userid=%s AND mailbox=%s AND lead_id IS NULL
          AND customer_id IS NULL AND business_lead_id IS NULL""",
        (link['lead_id'], Jsonb(link), row['id'], actor, mailbox))
    if cur.rowcount != 1:
        raise ValueError('mail_association_changed')


def run(actor, ids, apply, verify=False, confirmed_first_touch=False, *, prepare=False, sync_leads=False):
    webhook, fingerprint, extra, _, _ = config()
    if (fingerprint != MAIL_TARGET or extra.get('lead_relation') != RELATION
            or target()['fingerprint'] != LEAD_TARGET):
        raise ValueError('production_target_mismatch')
    principal = load_principal(actor)
    mailbox = authorize_mail(actor, 'read', principal)
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        conn.autocommit = True
        if conn.execute('SELECT current_database()').fetchone()[0] != 'utide_crm':
            raise ValueError('production_database_mismatch')
        deadline = time.monotonic() + 90
        while not conn.execute('SELECT pg_try_advisory_lock(%s)', (LOCK_KEY,)).fetchone()[0]:
            if time.monotonic() >= deadline:
                return [{'state': 'busy'}]
            time.sleep(2)
        cur.execute("""SELECT id FROM customer_email_interactions
            WHERE actor_userid=%s AND mailbox=%s AND direction='outbound'
              AND event_kind='sent' AND sent_at IS NOT NULL
              AND customer_id IS NULL AND business_lead_id IS NULL
              AND raw_data #>> '{mail_crm_projection,webhook_sync_v1,target}'=%s
              AND raw_data #>> '{mail_crm_projection,webhook_sync_v1,state}'='submitted_unverified'
              AND nullif(raw_data #>> '{mail_crm_projection,webhook_sync_v1,record_id}','') IS NOT NULL
              AND (%s::bigint[] IS NULL OR id=ANY(%s::bigint[]))
              AND (%s::bigint[] IS NOT NULL OR lead_id IS NULL)
            ORDER BY id""", (actor, mailbox, fingerprint, ids, ids, ids))
        selected = [r['id'] for r in cur.fetchall()]
        outcomes = []
        identity_ids = []
        for mail_id in selected:
            with conn.transaction():
                suffix = ' FOR UPDATE' if apply else ''
                cur.execute('SELECT * FROM customer_email_interactions WHERE id=%s AND actor_userid=%s AND mailbox=%s' + suffix,
                            (mail_id, actor, mailbox))
                row = cur.fetchone()
                marker = storage(row, 'mail').get(KEY, {}) if row else {}
                if (not row or row['customer_id'] or row['business_lead_id']
                        or marker.get('target') != fingerprint
                        or marker.get('state') != 'submitted_unverified' or not marker.get('record_id')):
                    outcomes.append({'id': mail_id, 'state': 'binding_changed'})
                    continue
                diagnostic = {}
                if verify and not address_roles(row)[2]:
                    try:
                        row, diagnostic = verify_headers(row, actor)
                    except Exception as error:
                        outcomes.append({'id': mail_id, 'state': 'header_lookup_failed',
                                         'error_type': type(error).__name__})
                        continue
                if diagnostic and diagnostic['state'] != 'headers_verified':
                    outcomes.append({'id': mail_id, 'state': diagnostic['state'], 'headers': diagnostic})
                    continue
                if confirmed_first_touch:
                    original = row
                    row = confirmed_first_touch_row(row)
                    if row is not original:
                        diagnostic = {'state': 'confirmed_first_touch_recipient'}
                state, desired, link = resolve(cur, row, principal, mailbox, pg_only=prepare or sync_leads)
                if prepare:
                    if state == 'unmatched' and not row['lead_id']:
                        identity_ids.append(mail_id)
                        state = 'identity_candidate'
                    if state == 'pg_link_ready' and apply:
                        from app.screening.intake_service import ScreeningIntakeService
                        load_principal(actor).require('ai_crm', 'read', actor)
                        ScreeningIntakeService._locked_authorization(cur, actor)
                        if authorize_mail(actor, 'read') != mailbox:
                            raise ValueError('mailbox_changed')
                        link['basis'] = [*link['basis'], 'historical_batch']
                        persist_link(cur, row, actor, mailbox, link)
                        state = 'pg_linked'
                    outcomes.append({'id': mail_id, 'state': state,
                                     **({'lead_id': link['lead_id']} if link else {})})
                    continue
                if sync_leads:
                    trace = (row.get('raw_data') or {}).get('mail_lead_link') or {}
                    if state == 'pg_already_linked' and trace.get('identity_rule') and trace.get('lead_id') == row['lead_id']:
                        outcomes.append({'id': mail_id, 'state': 'lead_sync_ready', 'lead_id': row['lead_id']})
                    else:
                        outcomes.append({'id': mail_id, 'state': 'legacy_binding_needs_review'})
                    continue
                if desired is None:
                    outcomes.append({'id': mail_id, 'state': state, **({'headers': diagnostic} if diagnostic else {})})
                    continue
                record_id = marker['record_id']
                patch = desired
                if link and diagnostic.get('state') == 'confirmed_first_touch_recipient':
                    link['basis'] = [*link['basis'], 'operator_confirmed_first_touch_recipient']
                if apply:
                    if authorize_mail(actor, 'read') != mailbox:
                        raise ValueError('mailbox_changed')
                    if patch:
                        send_update_record(webhook, record_id, patch)
                    if not row['lead_id']:
                        persist_link(cur, row, actor, mailbox, link)
                outcomes.append({'id': mail_id, 'state': ('submitted' if apply else 'update') if patch else 'unchanged',
                                 'fields': sorted(patch), 'lead_id': link['lead_id'],
                                 **({'headers': diagnostic} if diagnostic else {})})
        if prepare and apply and identity_ids:
            from app.mail.identity_intake import reconcile_identity
            reconcile_identity(actor, mailbox, identity_ids, model_budget=3)
            cur.execute("""SELECT id,lead_id,raw_data #>> '{mail_identity,state}' AS extraction_state,
                raw_data #>> '{mail_identity,identity,certainty}' AS certainty
                FROM customer_email_interactions WHERE actor_userid=%s AND mailbox=%s
                AND id=ANY(%s)""", (actor, mailbox, identity_ids))
            previous = {row['id']: row for row in cur.fetchall()}
            for item in outcomes:
                if item['state'] == 'identity_candidate' and item['id'] in previous:
                    result = previous[item['id']]
                    item.update(state='pg_linked' if result['lead_id'] else 'identity_pending',
                                lead_id=result['lead_id'], extraction_state=result['extraction_state'],
                                certainty=result['certainty'])
        if sync_leads and apply:
            from scripts.mail_followup_worker import project_leads
            identifiers = {item['lead_id'] for item in outcomes if item['state'] == 'lead_sync_ready'}
            results = project_leads(actor, identifiers, initial_ids=identifiers) if identifiers else {'items': []}
            by_id = {item['lead_id']: item['state'] for item in results['items']}
            for item in outcomes:
                if item['state'] == 'lead_sync_ready':
                    item['state'] = by_id.get(item['lead_id'], 'lead_sync_not_configured')
        return outcomes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--actor', choices=['cxw', 'QiGang'], required=True)
    parser.add_argument('--ids', type=lambda value: sorted({int(x) for x in value.split(',')}))
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument('--confirmed-first-touch', action='store_true')
    inputs.add_argument('--verify-headers', action='store_true')
    stages = parser.add_mutually_exclusive_group()
    stages.add_argument('--prepare-pg', action='store_true')
    stages.add_argument('--sync-leads', action='store_true')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if (args.apply or args.verify_headers) and (not args.ids or len(args.ids) > 20):
        parser.error('--apply or --verify-headers requires 1–20 explicit IDs from the preview')
    if args.confirmed_first_touch and not args.ids:
        parser.error('--confirmed-first-touch requires explicit IDs from the confirmed batch')
    if (args.prepare_pg or args.sync_leads) and (not args.ids or not args.confirmed_first_touch):
        parser.error('historical stages require explicit IDs and --confirmed-first-touch')
    try:
        items = run(args.actor, args.ids, args.apply, args.verify_headers, args.confirmed_first_touch,
                    prepare=args.prepare_pg, sync_leads=args.sync_leads)
    except Exception as error:
        print(json.dumps({'state': 'stopped', 'error_type': type(error).__name__}))
        return 1
    print(json.dumps({'counts': Counter(item['state'] for item in items),
                      'items': items if args.ids else [item for item in items if item['state'] == 'update']},
                     ensure_ascii=False))
    return int(any(item['state'] == 'busy' for item in items))


if __name__ == '__main__':
    raise SystemExit(main())
