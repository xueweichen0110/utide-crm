"""Link owned business mail to authorized AI leads using exact evidence only."""
from email.utils import getaddresses

from app.mail.addresses import outbound_recipients

# Attribution through a completed, actor-owned intake batch does not assign a salesperson.
CREATOR = """EXISTS (SELECT 1 FROM mail_import_rows ir JOIN mail_import_batches ib
    ON ib.batch_code=ir.batch_code WHERE COALESCE(ir.payload->>'screening_result_id',
        to_jsonb(ir)->>'screening_result_id')=s.id::text
    AND ib.actor_userid=%s AND ib.state IN ('imported','partially_failed')
    AND COALESCE(ib.plan->>'target_kind',to_jsonb(ib)->>'target_kind')='ai_lead'
    AND ir.kind='main' AND ir.state='created')"""


def external_addresses(row, mailbox):
    if row.get('direction') == 'outbound':
        values, verified = outbound_recipients(row)
        if not verified:
            return []
    elif row.get('direction') == 'inbound':
        values = [row.get('sender_email') or '']
    else:
        return []
    return sorted({address.strip().lower() for _, address in getaddresses(values)
                   if address and address.strip().lower() != mailbox.strip().lower()})


def choose_link(email_candidates, thread_candidates):
    email_ids = {r['id'] for r in email_candidates}
    thread_ids = {r['id'] for r in thread_candidates}
    ids = email_ids | thread_ids
    if not ids:
        return {'state':'unmatched','lead_id':None,'basis':[]}
    if len(ids) != 1:
        return {'state':'needs_review','lead_id':None,'basis':['conflicting_or_multiple_targets']}
    return {'state':'matched','lead_id':next(iter(ids)),
            'basis':(['exact_email'] if email_ids else []) + (['authorized_thread'] if thread_ids else [])}


def visible_lead(cur, principal, identifier):
    """No inference of ownership from an email or from company-name equality."""
    cur.execute('SELECT s.id,s.screening_id,s.company_name,s.contact_name,s.contact_email,s.outreach_owner_userid,s.next_action, '
                's.human_lead_tier,s.ai_lead_tier, '
                + CREATOR + ' AS intake_creator FROM lead_screening_results s WHERE s.id=%s',
                (principal.userid,identifier))
    row=cur.fetchone()
    if not row:
        return None
    owner=row.get('outreach_owner_userid')
    if not (principal.all('ai_crm','read') or
            ((owner==principal.userid or row.get('intake_creator')) and ('ai_crm','read_own') in principal.permissions)):
        return None
    return dict(row)


def linked_contact(cur, lead, mail):
    """Show the contact supported by this mail, even when the company row has no person."""
    from app.screening.ai_lead_sync import contact_rows

    raw = (mail.get('raw_data') or {}).get('mail_lead_link') or {}
    addresses = set(external_addresses(mail, mail['mailbox']))
    if raw.get('lead_id') == lead['id'] and raw.get('matched_address'):
        addresses.add(raw['matched_address'].strip().lower())
    if not addresses:
        return ''
    cur.execute("""SELECT ir.payload FROM mail_import_rows ir
        JOIN mail_import_batches ib USING (batch_code)
        WHERE ir.payload->>'screening_result_id'=%s AND ir.kind='main'
          AND ir.state='created' AND ib.plan->>'target_kind'='ai_lead'
          AND ib.state IN ('imported','partially_failed')""", (str(lead['id']),))
    traces = cur.fetchall()
    if len(traces) > 1:
        return ''
    matches = [contact for contact in contact_rows(lead, traces[0]['payload'] if traces else None)
               if contact['email'] in addresses]
    if raw.get('lead_id') == lead['id'] and raw.get('contact_id'):
        matches = [contact for contact in matches if contact.get('contact_id') == raw['contact_id']]
    if len(matches) != 1:
        return ''
    contact = matches[0]
    return f"{contact['name']} ({contact['email']})" if contact['name'] else contact['email']


def lead_sheet_record_id(cur, lead_id, mail):
    """Resolve the confirmed binding for the linked contact on the new lead sheet."""
    from app.mappings.ai_leads import target

    link = (mail.get('raw_data') or {}).get('mail_lead_link') or {}
    if link.get('lead_id') != lead_id:
        return None
    cur.execute("""SELECT ir.payload->'sync_targets'->(%s::text)->'rows' AS bindings
        FROM mail_import_rows ir JOIN mail_import_batches ib USING (batch_code)
        WHERE ir.payload->>'screening_result_id'=%s AND ir.kind='main'
          AND ir.state='created' AND ib.plan->>'target_kind'='ai_lead'
          AND ib.state IN ('imported','partially_failed')""",
        (target()['fingerprint'], str(lead_id)))
    traces = cur.fetchall()
    if len(traces) != 1:
        return None
    contact_id = link.get('contact_id')
    key = 'contact-id:' + contact_id if contact_id else 'company'
    binding = (traces[0]['bindings'] or {}).get(key) or {}
    if binding.get('state') != 'submitted_unverified':
        return None
    record_id = binding.get('record_id')
    return record_id if isinstance(record_id, str) and record_id.strip() else None


def candidates(cur, principal, row, mailbox):
    if not (principal.all('ai_crm','read') or ('ai_crm','read_own') in principal.permissions):
        return [], []
    scope=None if principal.all('ai_crm','read') else principal.userid
    addresses=external_addresses(row,mailbox)
    visible = '(%s::text IS NULL OR s.outreach_owner_userid=%s OR ' + CREATOR + ')'
    cur.execute('''SELECT s.id FROM lead_screening_results s WHERE ''' + visible + '''
        AND (lower(btrim(s.contact_email))=ANY(%s) OR EXISTS (
            SELECT 1 FROM mail_import_rows ir JOIN mail_import_batches ib USING (batch_code)
            CROSS JOIN LATERAL jsonb_array_elements(CASE
                WHEN jsonb_typeof(ir.payload->'contacts')='array'
                THEN ir.payload->'contacts' ELSE '[]'::jsonb END) AS c(contact)
            WHERE ir.payload->>'screening_result_id'=s.id::text
              AND ir.kind='main' AND ir.state='created'
              AND ib.plan->>'target_kind'='ai_lead'
              AND ib.state IN ('imported','partially_failed')
              AND lower(btrim(c.contact->>'email'))=ANY(%s)
        ))''',(scope,scope,principal.userid,addresses,addresses))
    by_email=[dict(r) for r in cur.fetchall()]
    cur.execute('''SELECT DISTINCT s.id FROM customer_email_interactions m
        JOIN lead_screening_results s ON s.id=m.lead_id
        WHERE m.actor_userid=%s AND m.mailbox=%s AND m.id<>%s
          AND m.message_id=ANY(%s)
          AND (%s <> 'inbound' OR (
              m.direction='outbound' AND m.event_kind='sent' AND m.sent_at<=%s
              AND EXISTS (SELECT 1 FROM unnest(m.recipient_emails) AS t(address)
                          WHERE lower(btrim(address))=ANY(%s))
          ))
          AND ''' + visible,
        (principal.userid,mailbox,row['id'],row.get('refs') or [],row.get('direction') or '',
         row.get('received_at'),addresses,scope,scope,principal.userid))
    return by_email,[dict(r) for r in cur.fetchall()]


def link_one(cur, principal, row, mailbox):
    """Caller owns transaction and has screened this actual email as business."""
    if row.get('actor_userid')!=principal.userid or row.get('mailbox')!=mailbox:
        raise ValueError('mail_scope_changed')
    if row.get('customer_id') or row.get('business_lead_id'):
        return {'state':'existing_crm_link','lead_id':row.get('lead_id')}
    if row.get('lead_id'):
        visible=visible_lead(cur,principal,row['lead_id'])
        return {'state':'already_linked' if visible else 'inaccessible_link',
                'lead_id':row['lead_id'] if visible else None}
    email,thread=candidates(cur,principal,row,mailbox)
    outcome=choose_link(email,thread)
    if outcome['state']=='matched':
        cur.execute('''UPDATE customer_email_interactions SET lead_id=%s,match_status='matched',updated_at=NOW()
            WHERE id=%s AND actor_userid=%s AND mailbox=%s AND lead_id IS NULL
              AND customer_id IS NULL AND business_lead_id IS NULL''',
            (outcome['lead_id'],row['id'],principal.userid,mailbox))
        if cur.rowcount!=1:
            raise ValueError('mail_link_changed')
    return outcome


def run(actor, mailbox):
    from app.db import get_connection
    from app.access_control import load_principal
    from app.mail.accounts import authorize_mail
    from app.mail.business_screening import projection_gate
    from app.mail.followup_scope import in_followup_scope
    from psycopg.rows import dict_row
    outcomes=[]
    after=0
    # Keyset scans continue past old unmatched messages, preventing starvation.
    with get_connection() as conn:
        while True:
            p=load_principal(actor)
            if authorize_mail(actor,'read',p)!=mailbox:
                raise ValueError('mailbox_changed')
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute('''SELECT id FROM customer_email_interactions
                    WHERE actor_userid=%s AND mailbox=%s AND id>%s ORDER BY id LIMIT 100''',
                    (actor,mailbox,after))
                ids=[r['id'] for r in cur.fetchall()]
            if not ids:break
            for identifier in ids:
                with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                    fresh=load_principal(actor)
                    if authorize_mail(actor,'read',fresh)!=mailbox:
                        raise ValueError('mailbox_changed')
                    cur.execute('''SELECT * FROM customer_email_interactions
                        WHERE id=%s AND actor_userid=%s AND mailbox=%s FOR UPDATE''',
                        (identifier,actor,mailbox))
                    row=cur.fetchone()
                    if row and in_followup_scope(cur,row,actor,mailbox) and projection_gate(cur,row,actor,mailbox):
                        outcomes.append({'id':identifier,**link_one(cur,fresh,row,mailbox)})
                conn.commit()
            after=ids[-1]
    return {'state':'completed','items':outcomes}
