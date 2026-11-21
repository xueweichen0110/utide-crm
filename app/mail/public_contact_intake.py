"""Conservative automatic intake for a company mailbox with original evidence."""
import re

from psycopg.rows import dict_row

from app.access_control import load_principal
from app.db import get_connection
from app.mail.business_screening import projection_gate, recipient_addresses
from app.screening.intake_service import ScreeningIntakeService

RULE = 'company_salutation_domain_v1'
PUBLIC_LOCAL_PARTS = {'info', 'sales', 'commerciale', 'contact', 'enquiries', 'inquiries'}


def normalized(value):
    return re.sub(r'[^a-z0-9]', '', value.casefold())


def public_contact_evidence(row):
    addresses = recipient_addresses(row)
    if len(addresses) != 1 or row.get('refs'):
        return None
    email = next(iter(addresses))
    local, _, domain = email.partition('@')
    labels = domain.split('.')
    if local not in PUBLIC_LOCAL_PARTS or len(labels) != 2:
        return None
    match = re.match(r'\s*(Dear ([A-Za-z][A-Za-z0-9 &.-]{1,60}) Team,)',
                     row.get('body_text') or '', re.IGNORECASE)
    if not match:
        return None
    quote, company = match.groups()
    if normalized(company) != labels[0].lower() or len(normalized(company)) < 3:
        return None
    if not re.search(r'(?<!\w)' + re.escape(company) + r'(?!\w)',
                     row.get('subject') or '', re.IGNORECASE):
        return None
    return company, quote, email


def reconcile_public_contacts(actor, mailbox, ids):
    principal = load_principal(actor)
    if not (principal.all('ai_crm', 'write') or ('ai_crm', 'write_own') in principal.permissions):
        return []
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT * FROM customer_email_interactions
            WHERE actor_userid=%s AND mailbox=%s AND id=ANY(%s)
              AND direction='outbound' AND event_kind='sent'
              AND customer_id IS NULL AND business_lead_id IS NULL
            ORDER BY id""", (actor, mailbox, ids))
        rows = cur.fetchall()
    eligible = []
    service = ScreeningIntakeService()
    for row in rows:
        link = (row.get('raw_data') or {}).get('mail_lead_link') or {}
        if row.get('lead_id'):
            if link.get('public_mail_rule') == RULE and link.get('lead_id') == row['lead_id']:
                eligible.append(row['lead_id'])
            continue
        evidence = public_contact_evidence(row)
        if not evidence or not row.get('message_id') or not projection_gate(None, row, actor, mailbox):
            continue
        company, quote, email = evidence
        try:
            result = service.auto_create_from_mail(
                principal, row['id'], company_name=company, company_quote=quote,
                contact_name='', contact_email=email, contact_kind='company_public',
                message_id=row['message_id'], evidence={'public_mail_rule': RULE},
            )
        except ValueError:
            # Conflicting or changed evidence remains unlinked for operator review.
            continue
        if result['state'] == 'created':
            eligible.append(result['lead_id'])
    return eligible
