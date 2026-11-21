"""Evidence-based identity fallback for explicitly scoped business mail."""
import logging
import os

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.access_control import load_principal
from app.db import get_connection
from app.mail.business_screening import is_external, projection_gate, recipient_addresses
from app.mail.verified_domains import verified_company
from app.mail.public_contact_intake import PUBLIC_LOCAL_PARTS
from app.screening.intake_service import ScreeningIntakeService, digest
from scripts.inspect_one_mail_company_20261119 import build_sources, extract_company, identity_sources

RULE = 'mail_identity_v1'


def external_address(row, mailbox):
    addresses = {email for email in recipient_addresses(row) if is_external(email, mailbox)}
    if len(addresses) == 1:
        return next(iter(addresses))
    return None


def contact_details(identity, address, mail_id):
    domain = address.rpartition('@')[2]
    public = address.partition('@')[0] in PUBLIC_LOCAL_PARTS
    referrals = [
        {**referral, 'kind': 'person', 'source_mail_id': mail_id}
        for referral in identity['referrals']
        if referral['email'].lower() != address
        and referral['email'].lower().rpartition('@')[2] == domain
        and domain not in {'gmail.com', 'outlook.com', 'hotmail.com', 'qq.com', 'yahoo.com'}
    ]
    return ('company_public' if public else 'person',
            '' if public else identity['contact']['name'], referrals)


def save_attempt(actor, mailbox, mail_id, result):
    with get_connection() as conn:
        conn.execute("""UPDATE customer_email_interactions
            SET raw_data=jsonb_set(COALESCE(raw_data,'{}'::jsonb),'{mail_identity}',%s)
            WHERE actor_userid=%s AND mailbox=%s AND id=%s""",
            (Jsonb(result), actor, mailbox, mail_id))


def reconcile_identity(actor, mailbox, ids, *, model_budget=None):
    principal = load_principal(actor)
    if model_budget is not None and not (
            principal.all('ai_crm', 'write') or ('ai_crm', 'write_own') in principal.permissions):
        logging.getLogger(__name__).warning('mail_identity_write_not_authorized actor=%s', actor)
        return set()
    principal.require('ai_crm', 'write', actor)
    model = os.environ.get('UTIDE_MAIL_SCREENING_MODEL', 'deepseek-flash')
    provider = 'DEEPSEEK' if model.lower().startswith('deepseek') else 'KIMI'
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT * FROM customer_email_interactions
            WHERE actor_userid=%s AND mailbox=%s AND id=ANY(%s)
              AND direction='outbound' AND event_kind='sent'
              AND customer_id IS NULL AND business_lead_id IS NULL
            ORDER BY id""", (actor, mailbox, ids))
        rows = cur.fetchall()

    initial = set()
    service = ScreeningIntakeService()
    calls = 0
    for row in rows:
        raw = row.get('raw_data') or {}
        link = raw.get('mail_lead_link') or {}
        if row.get('lead_id'):
            if link.get('identity_rule') == RULE and link.get('lead_id') == row['lead_id']:
                initial.add(row['lead_id'])
            continue
        address = external_address(row, mailbox)
        if not address or not row.get('message_id') or not projection_gate(None, row, actor, mailbox):
            continue
        domain_company = verified_company(address)
        if domain_company:
            try:
                result = service.auto_create_from_mail(
                    principal, row['id'], company_name=domain_company['company'],
                    company_quote='', contact_name='', contact_email=address,
                    contact_kind=('company_public' if address.partition('@')[0] in PUBLIC_LOCAL_PARTS
                                  else 'person'),
                    message_id=row['message_id'], evidence={'identity_rule': RULE},
                    allow_email_only=True, use_verified_domain=True,
                )
            except ValueError as error:
                logging.getLogger(__name__).warning(
                    'mail_verified_domain_pending actor=%s interaction_id=%s reason=%s',
                    actor, row['id'], str(error),
                )
                continue
            if result['state'] == 'created':
                initial.add(result['lead_id'])
            continue
        sources = identity_sources(build_sources(row))
        fingerprint = digest([RULE, model, row['message_id'], address, sources])
        cached = raw.get('mail_identity') or {}
        if cached.get('fingerprint') == fingerprint:
            logging.getLogger(__name__).warning(
                'mail_identity_cache actor=%s interaction_id=%s state=%s',
                actor, row['id'], cached.get('state'),
            )
        else:
            if model_budget is not None and calls >= model_budget:
                continue
            if not all(os.getenv(f'{provider}_{suffix}') for suffix in ('API_KEY', 'BASE_URL')):
                if model_budget is None:
                    raise ValueError('identity_model_not_configured')
                logging.getLogger(__name__).warning('mail_identity_model_not_configured actor=%s', actor)
                continue
            cached = {'fingerprint': fingerprint, 'state': 'started'}
            save_attempt(actor, mailbox, row['id'], cached)
            calls += 1
            try:
                identity, _ = extract_company(
                    sources, model, include_contact=True, actor=actor, interaction_id=row['id'], request_id=fingerprint,
                )
            except Exception as error:
                save_attempt(actor, mailbox, row['id'],
                             {**cached, 'state': 'failed', 'error_type': type(error).__name__})
                continue
            cached = {**cached, 'state': 'extracted', 'identity': identity}
            save_attempt(actor, mailbox, row['id'], cached)
        if cached.get('state') != 'extracted':
            continue
        identity = cached['identity']
        if identity['certainty'] != 'explicit':
            continue
        kind, name, referrals = contact_details(identity, address, row['id'])
        try:
            result = service.auto_create_from_mail(
                principal, row['id'], company_name=identity['company_name'],
                company_quote=identity['quote'], contact_name=name, contact_email=address,
                contact_kind=kind, message_id=row['message_id'], referred_contacts=referrals,
                evidence={'identity_rule': RULE, 'contact_quote': identity['contact']['quote']},
                allow_email_only=True,
            )
        except ValueError:
            continue
        if result['state'] == 'created':
            initial.add(result['lead_id'])
    return initial
