"""PG-led webhook projection, isolated from interactive Agent authorization."""
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.db import get_connection
from app.access_control import load_principal
from app.mail.accounts import account_configs, authorize_mail
from app.mail.workbench_sync import LOCK_KEY, active_actors, interval_seconds
from app.mail.prospects import prospect_workbench_cells, advice_from_row
from app.mail.advice import advice_cells
from app.mappings.mail_workbench import (encode_mail_workbench, MAIL_WORKBENCH_FIELDS,
                                        MAIL_WEBHOOK_OPTIONAL_SCHEMA, SCORE_VERSION_SELECT_FIELD_ID)
from app.wecom_client import send_add_record, send_update_record

KEY='webhook_sync_v1'
FIRST='first_webhook_submission_20261118'

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()

def action(marker,target,payload_hash):
    if not marker:return 'create'
    if marker.get('target')!=target:return 'blocked_target_changed'
    # A remote row confirmed manually deleted may be recreated against the same
    # target. The prior record_id is retained as evidence, never reused.
    if marker.get('state')=='remote_deleted':return 'create'
    if marker.get('state')!='submitted_unverified' or not marker.get('record_id'):return 'blocked_uncertain'
    return 'unchanged' if marker.get('payload_hash')==payload_hash else 'update'



def optional_fields(raw):
    result={}
    types={'development_advice':'text','score_result_version':'single_select',
           'first_touch_at':'text','lead_relation':'two_way_link_records'}
    if not isinstance(raw,dict) or set(raw)-set(types):raise ValueError('invalid optional field schema')
    for name,item in raw.items():
        if not isinstance(item,dict) or item.get('type')!=types[name] or not isinstance(item.get('field_id'),str) or not item['field_id'].strip():
            raise ValueError('optional field ID or type mismatch: '+name)
        if name == 'score_result_version' and item['field_id'].strip() != SCORE_VERSION_SELECT_FIELD_ID:
            raise ValueError('unverified score result version field ID')
        result[name]=item['field_id'].strip()
    base_ids = {v[0] for key, v in MAIL_WORKBENCH_FIELDS.items()
                if key != 'lead_id' or result.get('lead_relation') != v[0]}
    if len(set(result.values()))!=len(result) or set(result.values()) & base_ids:raise ValueError('field ID collision')
    return result

def config():
    webhook=os.getenv('UTIDE_MAIL_CRM_WEBHOOK_URL','').strip()
    url=urlsplit(webhook)
    if url.scheme!='https' or not url.hostname or url.username or url.password:raise ValueError('invalid webhook configuration')
    # Same fixed mapping contract as the 21 base columns; no per-server env needed.
    schema=dict(MAIL_WEBHOOK_OPTIONAL_SCHEMA)
    options=json.loads(os.getenv('UTIDE_MAIL_CRM_SELECT_OPTIONS_JSON') or '{}')
    if options.get('score_result_version'):
        schema['score_result_version']={'field_id':SCORE_VERSION_SELECT_FIELD_ID,'type':'single_select'}
    extra=optional_fields(schema)
    # Hash includes the complete URL but never logs or stores it in clear text.
    target=digest({'webhook':webhook,'doc':os.getenv('UTIDE_MAIL_CRM_DOC_ID',''),
                   'sheet':os.getenv('UTIDE_MAIL_CRM_SHEET_ID','')})
    return webhook,target,extra,options,json.loads(os.getenv('UTIDE_MAIL_CRM_OWNER_LABELS_JSON') or '{}')

def authorized(actor):
    p=load_principal(actor)
    if actor not in account_configs():raise ValueError('mailbox binding missing')
    return authorize_mail(actor,'read',p)

def actors():
    from app.mail.business_screening import excluded_actor
    result=[]
    for actor in active_actors():
        if excluded_actor(actor):continue
        try:result.append((actor,authorized(actor)))
        except Exception:continue
    return result

def load(cur,kind,identifier,actor,mailbox):
    if kind=='prospect':
        cur.execute('SELECT * FROM mail_prospects WHERE id=%s AND (created_by=%s OR owner_userid=%s) FOR UPDATE',(identifier,actor,actor))
    else:
        cur.execute('SELECT * FROM customer_email_interactions WHERE id=%s AND actor_userid=%s AND mailbox=%s FOR UPDATE',(identifier,actor,mailbox))
    return cur.fetchone()


def imported_advice(snapshot):
    """Preserve the imported next action; never manufacture five-part advice or IDs."""
    if not isinstance(snapshot, dict):
        raise ValueError('invalid imported score snapshot')
    value = snapshot.get('next_action')
    if value is None or value == '':
        return None
    if not isinstance(value, str):
        raise ValueError('imported next action must be text')
    if not value.strip():
        return None
    # Provenance remains in PG; the sales-facing cell contains only the advice.
    return value

def manual_development_advice(extended):
    item = (extended or {}).get('manual_development_advice')
    if item is None:
        return None
    if not isinstance(item, dict):
        raise ValueError('manual development advice must contain text')
    text = item.get('text')
    if not isinstance(text, str) or not text.strip() or len(text) > 4000:
        raise ValueError('manual development advice requires nonempty text up to 4000 characters')
    return text

def latest_confirmed_reply(cur, row):
    """Find the latest eligible reply to the exact outbound message."""
    from app.mail.business_screening import projection_header_allowed, recipient_addresses
    from app.mail.followup_scope import is_actual_sent

    if not (is_actual_sent(row) and row.get('message_id')):
        return None
    recipients = sorted(recipient_addresses(row))
    if not recipients:
        return None
    cur.execute("""SELECT id,mailbox,direction,event_kind,raw_data,received_at,sender_email
        FROM customer_email_interactions
        WHERE actor_userid=%s AND mailbox=%s AND (lead_id IS NULL OR lead_id=%s)
          AND direction='inbound' AND received_at >= %s AND refs ? %s
          AND event_kind IN ('reply_unreviewed','human_reply')
          AND lower(btrim(sender_email))=ANY(%s)
          AND customer_id IS NULL AND business_lead_id IS NULL
        ORDER BY received_at DESC,id DESC""",
        (row['actor_userid'], row['mailbox'], row.get('lead_id'), row['sent_at'],
         row['message_id'], recipients))
    return next((reply for reply in cur if projection_header_allowed(reply)), None)


def beijing_mail_time(value):
    if value.utcoffset() is None:
        raise ValueError('mail timestamp missing timezone')
    return value.astimezone(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d %H:%M')


INQUIRY_REQUEST = re.compile(
    r'\b(?:request for quotation|rfq|please (?:quote|send (?:a |your )?quotation)|'
    r'could you (?:quote|provide (?:a |your )?quote))\b|请报价|烦请报价|询价单|请提供报价',
    re.IGNORECASE,
)


def business_mail_type(cur, row, fallback, allowed):
    if row.get('direction') == 'inbound' and '询盘' in allowed:
        opening = re.split(r'(?m)^\s*(?:>+|[- ]*Original Message[- ]*|发件人[：:])',
                           (row.get('body_text') or '')[:3000], maxsplit=1, flags=re.I)[0]
        subject = row.get('subject') or ''
        if re.match(r'^\s*(?:re|fw|fwd|回复|转发)\s*[:：]', subject, re.I):
            subject = ''
        if INQUIRY_REQUEST.search(subject + '\n' + opening):
            return '询盘'
    if (row.get('direction') == 'outbound' and '首次触达' in allowed
            and row.get('lead_id') and row.get('sent_at') and not row.get('refs')
            and not re.match(r'^\s*(?:re|fw|fwd|回复|转发)\s*[:：]', row.get('subject') or '', re.I)):
        cur.execute("""SELECT id FROM customer_email_interactions
            WHERE lead_id=%s AND actor_userid=%s AND mailbox=%s
              AND ((direction='outbound' AND event_kind='sent' AND (sent_at,id)<(%s,%s))
                OR (direction='inbound' AND received_at<=%s))
            LIMIT 1""", (row['lead_id'], row['actor_userid'], row['mailbox'],
                         row['sent_at'], row['id'], row['sent_at']))
        if not cur.fetchone():
            return '首次触达'
    return fallback


def payload(cur,kind,row,actor,extra,options,labels,mailbox=None):
    if kind=='prospect':
        cur.execute('SELECT * FROM mail_prospect_contacts WHERE prospect_id=%s ORDER BY id FOR SHARE',(row['id'],))
        cells=prospect_workbench_cells(row,cur.fetchall(),labels)
        cur.execute('SELECT * FROM mail_prospect_advice WHERE prospect_id=%s ORDER BY generated_at DESC,id DESC LIMIT 1 FOR SHARE',(row['id'],))
        advice=cur.fetchone()
        manual = manual_development_advice(row.get('extended_data'))
        if extra and advice and advice.get('result_id'):
            rendered=advice_cells(advice_from_row(dict(advice)))
            cells.update({k:v for k,v in rendered.items() if k in extra})
        elif manual is None and 'development_advice' in extra:
            original = imported_advice(row.get('score_snapshot') or {})
            if original:
                cells['development_advice'] = original
        if manual is not None and 'development_advice' in extra:
            cells['development_advice'] = manual
        prospect_id = row['id']
    else:
        from app.mail.crm_projection import project
        from app.mail.lead_link import lead_sheet_record_id, linked_contact, visible_lead
        principal = load_principal(actor)
        lead = visible_lead(cur, principal, row['lead_id']) if row.get('lead_id') else None
        if row.get('lead_id') and lead is None:
            raise ValueError('mail lead link inaccessible')
        if not row.get('logical_key'):raise ValueError('mail logical identity missing')
        cur.execute('''SELECT COUNT(*) AS n FROM customer_email_interactions
            WHERE actor_userid=%s AND mailbox=%s AND logical_key=%s AND direction=%s''',
            (actor,row['mailbox'],row['logical_key'],row['direction']))
        if cur.fetchone()['n']!=1:raise ValueError('duplicate mail logical identity requires reconciliation')
        source=dict(row)
        # Private projection copy, after semantic approval; preserve raw ingestion evidence.
        source['raw_data'] = {**(row.get('raw_data') or {}), 'mail_classification': 'business'}
        value=project(source,'utide_crm',allow_unlinked=True)
        value['mail_type'] = business_mail_type(
            cur, row, value.get('mail_type'), options.get('mail_type', ()))
        cells={'company':lead['company_name'] if lead else '',
               'contact':linked_contact(cur, lead, row) if lead else '',
               'record_id':value['record_no'],'subject':value['subject'],'body':value['body'],
               'direction':{'inbound':'\u6536\u5230','outbound':'\u53d1\u51fa'}[value['direction']],
               'sender':value['sender'],'recipients':value['recipients'],'cc':value['cc'],
               'message_id':value['message_id'],'processing_status':value['processing_status']}
        for name in ('occurred_at','thread_id','delivery_status','mail_type'):
            if value.get(name):
                # These are optional single-select displays. Unknown choices must
                # neither invent options nor block the required mail content.
                if name in ('delivery_status','mail_type') and value[name] not in options.get(name,()):
                    continue
                if name == 'occurred_at':
                    cells[name] = beijing_mail_time(datetime.fromisoformat(value[name]))
                else:
                    cells[name]=value[name]
        if labels.get(actor):cells['owner']=labels[actor]
        reply = latest_confirmed_reply(cur, row)
        if reply:
            cells['processing_status'] = '已回复'
            cells['reply_at'] = beijing_mail_time(reply['received_at'])
            contact = linked_contact(cur, lead, reply) if lead else ''
            cells['reply_sender'] = contact or reply['sender_email']
        if lead:
            if extra.get('lead_relation') != MAIL_WORKBENCH_FIELDS['lead_id'][0]:
                cells['lead_id'] = lead['screening_id']
            if 'lead_relation' in extra:
                record_id = lead_sheet_record_id(cur, lead['id'], row)
                if record_id:
                    cells['lead_relation'] = record_id
            if 'development_advice' in extra and lead.get('next_action'):
                cells['development_advice'] = '\n'.join(
                    line.strip() for line in lead['next_action'].splitlines() if line.strip())
            tier = (lead.get('human_lead_tier') or lead.get('ai_lead_tier') or '').strip().upper()
            if ('score_result_version' in extra and tier in {'S', 'A', 'B1', 'B2'}
                    and tier in options.get('score_result_version', ())):
                cells['score_result_version'] = tier
        else:
            cells['processing_status'] = '待关联｜' + cells['processing_status']
        prospect_id = None
    if 'first_touch_at' in extra:
        from app.mail.first_touch import first_touch
        if not mailbox:
            raise ValueError('mailbox required for first touch evidence')
        if kind == 'mail':
            from app.mail.first_touch import first_touch_lead
            timestamp = first_touch_lead(cur, row.get('lead_id'), actor, mailbox)
        else:
            timestamp = first_touch(cur, prospect_id, actor, mailbox)
        if timestamp:
            cells['first_touch_at'] = timestamp
    if len(cells.get('body',''))>int(os.getenv('UTIDE_MAIL_CRM_BODY_LIMIT','2000')):raise ValueError('body exceeds configured limit')
    # Only already-persisted lead advice is copied. Scheduled projection must not
    # adopt or display a model candidate merely because a legacy flag is enabled.
    if len(cells.get('development_advice', '')) > int(os.getenv('UTIDE_MAIL_CRM_ADVICE_LIMIT', '4000')):
        raise ValueError('development advice exceeds configured limit')
    return encode_mail_workbench(cells,options,extra)

def storage(row,kind):
    return (row.get('projection') if kind=='prospect' else (row.get('raw_data') or {}).get('mail_crm_projection')) or {}

def marker_for(old,target):
    marker=old.get(KEY)
    if marker:return marker
    first=old.get(FIRST)
    if first:
        if first.get('state')!='submitted_unverified' or not first.get('record_id'):raise ValueError('first submission uncertain')
        # Explicit operator target confirmation required for adopting legacy bindings.
        if os.getenv('UTIDE_MAIL_WEBHOOK_ADOPT_TARGET_SHA256')!=target:raise ValueError('legacy adoption target not confirmed')
        return {'state':'submitted_unverified','record_id':first['record_id'],'target':target}
    if old.get('state','pending')!='pending':raise ValueError('legacy projection requires reconciliation')
    return None

def persist(conn,kind,identifier,marker):
    payload_value={KEY:marker,'state':'needs_review','retry':False,'reason':'webhook_pg_only_requires_remote_reconciliation'}
    if kind=='prospect':
        conn.execute("UPDATE mail_prospects SET projection=COALESCE(projection,'{}'::jsonb)||%s WHERE id=%s",(Jsonb(payload_value),identifier))
    else:
        conn.execute("UPDATE customer_email_interactions SET raw_data=jsonb_set(COALESCE(raw_data,'{}'::jsonb),'{mail_crm_projection}',COALESCE(raw_data->'mail_crm_projection','{}'::jsonb)||%s) WHERE id=%s",(Jsonb(payload_value),identifier))

def process(conn,cur,kind,identifier,actor,mailbox,cfg,apply, *, linked_update_only=False):
    from app.mail.business_screening import excluded_actor
    if excluded_actor(actor):
        return {'kind':kind,'id':identifier,'state':'not_projected_excluded_actor'}
    if kind!='mail':
        return {'kind':kind,'id':identifier,'state':'not_projected_not_actual_mail'}
    webhook,target,extra,options,labels=cfg
    association_state='linked'
    with conn.transaction():
        row=load(cur,kind,identifier,actor,mailbox)
        if not row:raise ValueError('object ownership changed')
        if kind == 'mail':
            from app.mail.followup_scope import in_followup_scope
            if not in_followup_scope(cur, row, actor, mailbox):
                return {'kind':kind,'id':identifier,'state':'not_projected_unsent_or_unanchored'}
            from app.mail.business_screening import projection_gate
            if not projection_gate(cur, row, actor, mailbox):
                return {'kind': kind, 'id': identifier, 'state': 'not_projected_screening'}
            if not row.get('lead_id'):
                from app.mail.lead_link import candidates, choose_link, link_one
                principal=load_principal(actor)
                if row.get('customer_id') or row.get('business_lead_id'):
                    return {'kind':kind,'id':identifier,'state':'needs_review_existing_crm_target'}
                email,thread=candidates(cur,principal,row,mailbox)
                outcome=choose_link(email,thread)
                association_state=outcome['state']
                if row.get('direction') == 'inbound' and association_state == 'unmatched':
                    from app.mail.filtering import BUSINESS
                    if not BUSINESS.search((row.get('subject') or '') + '\n' + (row.get('body_text') or '')):
                        return {'kind':kind,'id':identifier,'state':'not_projected_pending_review',
                                'association_state':association_state}
                if outcome['state']=='matched':
                    if apply:
                        link_one(cur,principal,row,mailbox)
                    row=dict(row,lead_id=outcome['lead_id'])
        values=payload(cur,kind,row,actor,extra,options,labels,mailbox)
        fingerprint=digest(values)
        previous=marker_for(storage(row,kind),target)
        todo=action(previous,target,fingerprint)
        if linked_update_only and (association_state != 'linked' or not values.get(extra.get('lead_relation'))
                                   or todo not in ('update', 'unchanged')):
            return {'kind':kind,'id':identifier,'state':'blocked_linked_update_only'}
        if not apply or todo not in ('create','update'):
            return {'kind':kind,'id':identifier,'state':todo,'association_state':association_state}
        if authorized(actor)!=mailbox:raise ValueError('mailbox changed')
        marker={'state':'attempt_started','target':target,'payload_hash':fingerprint,
                'record_id':(previous or {}).get('record_id'),'at':datetime.now(timezone.utc).isoformat(),
                'revision':row.get('revision'),'association_state':association_state}
        persist(conn,kind,identifier,marker)
    # Attempt committed before any network operation. A crash quarantines the object.
    with conn.transaction():
        latest=load(cur,kind,identifier,actor,mailbox)
        if not latest or authorized(actor)!=mailbox:raise ValueError('identity or ownership changed after attempt')
        if kind == 'mail':
            from app.mail.followup_scope import in_followup_scope
            if not in_followup_scope(cur, latest, actor, mailbox):
                raise ValueError('mail followup scope changed after attempt')
            from app.mail.business_screening import projection_gate
            if not projection_gate(cur, latest, actor, mailbox):
                raise ValueError('mail screening changed after attempt')
        current=payload(cur,kind,latest,actor,extra,options,labels,mailbox)
        if digest(current)!=fingerprint:raise ValueError('object changed after attempt')
        try:
            if todo=='update':send_update_record(webhook,marker['record_id'],values)
            else:
                marker['record_id']=send_add_record(webhook,values)
                if not marker['record_id']:raise ValueError('missing record acknowledgment')
            marker['state']='submitted_unverified'
        except Exception as error:
            marker['state']='outcome_unknown';marker['error_type']=type(error).__name__
        persist(conn,kind,identifier,marker)
    return {'kind':kind,'id':identifier,'state':marker['state'],'association_state':association_state}

def safe_error(error):
    known={'legacy adoption target not confirmed':'legacy_target_confirmation_required',
           'legacy projection requires reconciliation':'legacy_projection_conflict',
           'first submission uncertain':'prior_submission_uncertain',
           'mail prospect link missing or ambiguous':'mail_link_ambiguous',
           'duplicate mail logical identity requires reconciliation':'mail_identity_duplicate',
           'mail logical identity missing':'mail_identity_missing',
           'mail lead link inaccessible':'mail_lead_inaccessible',
           'body exceeds configured limit':'body_limit_exceeded',
           'object changed after attempt':'object_changed',
           'identity or ownership changed after attempt':'identity_changed'}
    return known.get(str(error),'projection_blocked_'+type(error).__name__)

def run_once(apply=False, *, actor=None, ids=None, linked_update_only=False):
    if os.getenv('UTIDE_MAIL_WEBHOOK_SYNC_ENABLED')!='1':return {'state':'disabled','items':[]}
    cfg=config();results=[]
    with get_connection() as conn:
        conn.autocommit=True
        if conn.execute('SELECT current_database()').fetchone()[0]!='utide_crm':raise ValueError('wrong database')
        if not conn.execute('SELECT pg_try_advisory_lock(%s)',(LOCK_KEY,)).fetchone()[0]:return {'state':'busy','items':[]}
        try:
            with conn.cursor(row_factory=dict_row) as cur:
                for current_actor,mailbox in actors():
                    if actor and current_actor!=actor:
                        continue
                    for kind in ('mail',):
                        after=0
                        while True:
                            if kind=='prospect':
                                cur.execute('SELECT id FROM mail_prospects WHERE (created_by=%s OR owner_userid=%s) AND id>%s ORDER BY id LIMIT 100',(current_actor,current_actor,after))
                            else:
                                cur.execute("""SELECT c.id FROM customer_email_interactions c
                                    WHERE c.actor_userid=%s AND c.mailbox=%s
                                      AND c.id>%s AND (%s::bigint[] IS NULL OR c.id=ANY(%s::bigint[]))
                                      ORDER BY c.id LIMIT 100""",(current_actor,mailbox,after,ids,ids))
                            page_ids=[r['id'] for r in cur.fetchall()]
                            if not page_ids:break
                            for identifier in page_ids:
                                try:results.append(process(conn,cur,kind,identifier,current_actor,mailbox,cfg,apply,
                                    **({"linked_update_only": True} if linked_update_only else {})))
                                except Exception as error:results.append({'kind':kind,'id':identifier,'state':'blocked','error_type':type(error).__name__,'error_code':safe_error(error)})
                            after=page_ids[-1]
        finally:conn.execute('SELECT pg_advisory_unlock(%s)',(LOCK_KEY,))
    return {'state':'completed_with_errors' if any(r['state'].startswith('blocked') or r['state'] in ('outcome_unknown','attempt_started') for r in results) else 'completed','target_fingerprint':cfg[1],'mode':'apply' if apply else 'check','items':results}
