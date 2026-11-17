"""Opt-in PG -> dedicated WeCom mail table. PG remains the sole body master."""
from contextlib import contextmanager
from datetime import datetime,timezone
import hashlib,json,os,time
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.db import get_connection,DB_CONFIG
from app.access_control import load_principal
from app.mail.accounts import authorize_mail
from app.mail.engagement import business,metadata
from app.mail.filtering import SECURITY,BUSINESS

TITLES={'key':'同步键','owner':'负责人','mailbox':'邮箱','subject':'邮件主题','direction':'收发方向',
        'status':'邮件状态','occurred_at':'邮件时间','message_id':'原邮件标识','source_id':'PG邮件编号',
        'target_kind':'关联类型','target_id':'关联PG编号','sender':'发件人','recipients':'收件人'}

MAIL_TYPES={'business':'业务邮件','auto_reply':'自动回复','failure_notice':'退信','bounce':'退信',
            'promotion':'营销通知'}
PROJECTION_STATES=('pending','failed','creating','outcome_unknown','stale')
TEXT_FIELD_TYPES={1,'1','FIELD_TYPE_TEXT','text'}


def processing_status(row):
    if row.get('direction')=='outbound':return '待回复'
    if row.get('event_kind') in ('reply_unreviewed','human_reply'):return '待处理回复'
    return '跟进中'


def delivery_status(row):
    return '待确认' if row.get('direction')=='outbound' else None


def project(row,database,*,allow_unlinked=False):
    if not business(row):raise ValueError('not_confirmed_business_mail')
    if SECURITY.search(row.get('subject') or '') and not BUSINESS.search(row.get('subject') or ''):raise ValueError('security_mail_not_exportable')
    body=row.get('body_text') or ''
    if '[邮件超过' in body or '[正文超过' in body or metadata(row).get('body_omitted'):raise ValueError('original_body_incomplete')
    targets=[(k,row.get(column)) for k,column in [('lead','lead_id'),('business_lead','business_lead_id'),('customer','customer_id')] if row.get(column)]
    if not targets and row.get('prospect_id') and allow_unlinked:
        kind,target='prospect',str(row['prospect_id'])
    elif not targets and allow_unlinked and metadata(row).get('mail_classification')=='business':
        kind,target='unlinked',''
    elif len(targets)==1:kind,target=targets[0]
    else:raise ValueError('business_target_missing_or_ambiguous')
    key=hashlib.sha256(json.dumps([database,row['actor_userid'],row['mailbox'],row.get('logical_key') or str(row['id']),row['direction']]).encode()).hexdigest()
    when=row.get('sent_at') if row['direction']=='outbound' else row.get('received_at')
    addresses=metadata(row).get('address_headers_v1')
    verified=isinstance(addresses,dict) and all(isinstance(addresses.get(k),list)
        and all(isinstance(v,str) for v in addresses[k]) for k in ('to','cc'))
    category=metadata(row).get('mail_classification') or row.get('event_kind')
    return {'key':key,'record_no':f'MF-{row["id"]:08d}','owner':row['actor_userid'],'owner_userid':'',
        'mailbox':row['mailbox'],'subject':row.get('subject') or '',
        'body':body,'direction':row['direction'],'status':row.get('event_kind') or 'unreviewed',
        'occurred_at':when.isoformat() if when else '',
        'message_id':row.get('message_id') or '',
        'source_id':str(row['id']),'target_kind':kind,'target_id':str(target),
        'sender':row.get('sender_email') or '',
        'recipients':', '.join(addresses['to'] if verified else row.get('recipient_emails') or []),
        'cc':', '.join(addresses['cc']) if verified else '',
        'contact':str(row['contact_id']) if row.get('contact_id') else None,
        'activity':str(row['crm_activity_id']) if row.get('crm_activity_id') else None,
        'thread_id':row.get('thread_id'),
        'processing_status':processing_status(row),
        'mail_type':MAIL_TYPES.get(category,'待判断'),
        'delivery_status':delivery_status(row),
        'address_roles_verified':verified}

class WeComMailSink:
    def __init__(self):
        from app.wecom_client import list_smartsheet_fields
        self.auth={'corp_id':os.getenv('WECOM_CORP_ID'),'corp_secret':os.getenv('WECOM_SMARTSHEET_CORP_SECRET'),
            'doc_id':os.getenv('UTIDE_MAIL_CRM_DOC_ID'),'sheet_id':os.getenv('UTIDE_MAIL_CRM_SHEET_ID')}
        if not all(self.auth.values()):raise ValueError('mail_crm_not_configured')
        if os.getenv('UTIDE_MAIL_CRM_ROW_PERMISSIONS_VERIFIED')!='1':raise ValueError('mail_crm_row_permissions_not_verified')
        self.owners=json.loads(os.getenv('UTIDE_MAIL_CRM_OWNER_MAP_JSON') or '{}')
        self.labels=json.loads(os.getenv('UTIDE_MAIL_CRM_OWNER_LABELS_JSON') or '{}')
        if not isinstance(self.labels,dict) or not all(isinstance(k,str) and isinstance(v,str) for k,v in self.labels.items()):
            raise ValueError('mail_workbench_owner_labels_invalid')
        fields=list_smartsheet_fields(**self.auth)
        mapping={}
        for field in fields:mapping.setdefault(field.get('field_title'),[]).append(field.get('field_id'))
        self.layout=os.getenv('UTIDE_MAIL_CRM_LAYOUT','legacy')
        if self.layout=='workbench21':
            from app.mappings.mail_workbench import MAIL_WORKBENCH_FIELDS
            if any(mapping.get(title)!=[identifier] for identifier,tag in MAIL_WORKBENCH_FIELDS.values()):
                raise ValueError('mail_workbench_schema_changed')
            self.options=json.loads(os.getenv('UTIDE_MAIL_CRM_SELECT_OPTIONS_JSON') or '{}')
            if not isinstance(self.options,dict) or any(not isinstance(v,list) or not all(isinstance(x,str) for x in v) for v in self.options.values()):
                raise ValueError('mail_workbench_options_invalid')
            # Conservative, configurable guard. The platform limit is NOT verified;
            # exceeding it stops visibly instead of silently truncating the body.
            self.body_limit=max(200,min(30000,int(os.getenv('UTIDE_MAIL_CRM_BODY_LIMIT','2000'))))
            self.fields={key:pair[0] for key,pair in MAIL_WORKBENCH_FIELDS.items()}
            self.fields['key']=self.fields['record_id']
            self.body_fields=[self.fields['body']]
            self.extra_fields=self._resolve_extra_fields(fields,mapping)
            self.advice_limit=max(100,min(30000,int(os.getenv('UTIDE_MAIL_CRM_ADVICE_LIMIT','4000'))))
            self.version_limit=max(10,min(500,int(os.getenv('UTIDE_MAIL_CRM_SCORE_VERSION_LIMIT','200'))))
            return
        if self.layout!='legacy':raise ValueError('mail_crm_layout_invalid')
        if any(len(mapping.get(title,[]))!=1 for title in TITLES.values()):raise ValueError('mail_crm_fields_missing_or_ambiguous')
        self.fields={key:mapping[title][0] for key,title in TITLES.items()}
        self.body_fields=[]
        for n in range(1,21):
            ids=mapping.get('邮件原文'+str(n),[])
            if not ids:break
            if len(ids)!=1:raise ValueError('ambiguous_body_field')
            self.body_fields.append(ids[0])
        if not self.body_fields:raise ValueError('mail_crm_body_fields_missing')
    @staticmethod
    def _resolve_extra_fields(fields,mapping):
        """Resolve the two new text columns from verified metadata; never invent IDs.

        Both must be configured together. Unconfigured means keep projecting the
        original 21 columns and report the advice as not synced.
        """
        from app.mappings.mail_workbench import MAIL_WORKBENCH_OPTIONAL_FIELDS
        raw=os.getenv('UTIDE_MAIL_CRM_EXTRA_FIELD_IDS_JSON') or '{}'
        try:data=json.loads(raw)
        except ValueError:raise ValueError('mail_workbench_extra_fields_invalid_json') from None
        if not isinstance(data,dict) or set(data)-set(MAIL_WORKBENCH_OPTIONAL_FIELDS):
            raise ValueError('mail_workbench_extra_fields_unknown_name')
        configured={name:str(value).strip() for name,value in data.items() if str(value or '').strip()}
        if not configured:return {}
        missing=set(MAIL_WORKBENCH_OPTIONAL_FIELDS)-set(configured)
        if missing:
            raise ValueError('mail_workbench_extra_fields_incomplete：开发建议与评分结果版本必须同时配置')
        if len(set(configured.values()))!=len(configured):
            raise ValueError('mail_workbench_extra_fields_duplicate_id')
        by_id={field.get('field_id'):field for field in fields}
        for name,field_id in configured.items():
            title=MAIL_WORKBENCH_OPTIONAL_FIELDS[name]
            field=by_id.get(field_id)
            if not field:
                raise ValueError(f'mail_workbench_extra_field_missing：{title}（{field_id}）不在表格中，请核对字段ID')
            if field.get('field_title')!=title:
                raise ValueError(f'mail_workbench_extra_field_title_mismatch：{field_id} 实际标题为'
                                 f'“{field.get("field_title")}”，应为“{title}”')
            if field.get('field_type') not in TEXT_FIELD_TYPES:
                raise ValueError(f'mail_workbench_extra_field_not_text：{title}（{field_id}）的字段类型为'
                                 f'{field.get("field_type")}，应为文本')
            if mapping.get(title)!=[field_id]:
                raise ValueError(f'mail_workbench_extra_field_ambiguous：{title} 未唯一映射到 {field_id}')
        return configured
    def values(self,value):
        if getattr(self,'layout','legacy')=='workbench21':
            return self.workbench_values(value)
        if not self.owners.get(value['owner']):raise ValueError('crm_owner_not_configured')
        if len(value['body'])>2000*len(self.body_fields):raise ValueError('crm_full_body_needs_more_fields')
        result={field:value[key] for key,field in self.fields.items()}
        result[self.fields['owner']]=[{'user_id':self.owners[value['owner']]}]
        for n,field in enumerate(self.body_fields):result[field]=value['body'][n*2000:(n+1)*2000]
        return result
    def workbench_values(self,value):
        from app.mappings.mail_workbench import encode_mail_workbench
        if len(value['body'])>self.body_limit:raise ValueError('mail_body_exceeds_configured_cell_limit')
        # The deterministic readable record number is the stable sync key.
        # No lookup by subject, company or recipient is permitted.
        cells={'record_id':value.get('record_no') or value['key'],'message_id':value['message_id'],
            'subject':value['subject'],'body':value['body'],
            'direction':{'inbound':'收到','outbound':'发出'}[value['direction']],
            'sender':value['sender'],'recipients':value['recipients'],
            'processing_status':value.get('processing_status') or '待处理',
            'occurred_at':value['occurred_at']}
        owner=value.get('owner_userid')
        if owner and self.labels.get(owner):cells['owner']=self.labels[owner]
        if value.get('address_roles_verified'):cells['cc']=value['cc']
        if value['target_kind']=='customer':cells['customer_id']=value['target_id']
        elif value['target_kind']=='business_lead':cells['lead_id']=value['target_id']
        # Do not mix historical screening identifiers with business lead IDs.
        for name in ('contact','activity','company','reply_at','reply_sender','thread_id','mail_type','delivery_status'):
            if value.get(name) is not None:cells[name]=value[name]
        # Advice columns are written only after both real field IDs are verified.
        if getattr(self,'extra_fields',{}):
            advice=value.get('development_advice')
            version=value.get('score_result_version')
            if len(advice or '')>self.advice_limit:
                raise ValueError(f'开发建议 {len(advice)} 字符，超过配置上限 {self.advice_limit}；未写入，不截断')
            if len(version or '')>self.version_limit:
                raise ValueError(f'评分结果版本 {len(version)} 字符，超过配置上限 {self.version_limit}；未写入')
            if advice:cells['development_advice']=advice
            if version:cells['score_result_version']=version
        return encode_mail_workbench(cells,self.options,getattr(self,'extra_fields',{}))
    def lookup(self,key):
        from app.wecom_client import query_smartsheet_records
        return query_smartsheet_records(**self.auth,field_id=self.fields['key'],expected_value=key,max_rows=10000)
    def write(self,record_id,values):
        webhook=(os.getenv('UTIDE_MAIL_CRM_WEBHOOK_URL') or '').strip()
        if webhook:
            from urllib.parse import urlsplit
            url=urlsplit(webhook)
            if url.scheme!='https' or not url.hostname or url.username or url.password:
                raise ValueError('mail_crm_webhook_invalid')
            from app.wecom_client import send_add_record,send_update_record
            if record_id:
                send_update_record(webhook,record_id,values)
                return record_id
            return send_add_record(webhook,values)
        from app.wecom_client import add_smartsheet_record,update_smartsheet_record
        if record_id:update_smartsheet_record(**self.auth,record_id=record_id,values=values,key_type='CELL_VALUE_KEY_TYPE_FIELD_ID');return record_id
        return add_smartsheet_record(**self.auth,values=values,key_type='CELL_VALUE_KEY_TYPE_FIELD_ID')
    def verify(self,record,value):
        from app.wecom_client import _plain_text_cell_value
        cells=record.get('values') or {}
        if getattr(self,'layout','legacy')=='workbench21':
            expected=self.workbench_values(value)
            return all(_plain_text_cell_value(cells.get(key))==_plain_text_cell_value(wanted)
                       for key,wanted in expected.items())
        if ''.join(_plain_text_cell_value(cells.get(field)) for field in self.body_fields)!=value['body']:return False
        for key in ('key','subject','status','occurred_at','message_id','target_kind','target_id'):
            if _plain_text_cell_value(cells.get(self.fields[key]))!=value[key]:return False
        owners=cells.get(self.fields['owner']) or []
        return any(isinstance(item,dict) and item.get('user_id')==self.owners[value['owner']] for item in owners)

class ProjectionRepository:
    def enrich(self,row,value):
        """Only own mailbox evidence; no model inference and no business writes."""
        if not row.get('message_id'):return value
        with get_connection() as conn:
            conn.execute('SET TRANSACTION READ ONLY')
            reply=conn.execute('''SELECT sender_email,received_at FROM customer_email_interactions
                WHERE actor_userid=%s AND mailbox=%s AND direction='inbound'
                AND refs ? %s AND received_at >= %s
                AND event_kind IN ('reply_unreviewed','human_reply')
                AND response_status IN ('human_reply','positive','negative')
                AND COALESCE(raw_data->>'mail_classification','') NOT IN ('security_notice','promotion')
                ORDER BY received_at DESC,id DESC LIMIT 1''',
                (row['actor_userid'],row['mailbox'],row['message_id'],row.get('sent_at') or row.get('received_at'))).fetchone()
            if reply:
                value.update(reply_sender=reply[0],reply_at=reply[1].isoformat())
            if row['direction']=='outbound':
                states=conn.execute('''SELECT state FROM mail_send_actions
                    WHERE actor_userid=%s AND mailbox=%s
                    AND btrim(result->>'message_id','<>')=%s
                    AND result->>'envelope_from'=%s ORDER BY created_at DESC LIMIT 2''',
                    (row['actor_userid'],row['mailbox'],row['message_id'],row['mailbox'])).fetchall()
                if len(states)==1:
                    value['delivery_status']={'accepted':'已提交','failed':'投递失败'}.get(states[0][0],'待确认')
        return value

    def associate(self,row,kind,target):
        columns={'lead':'lead_id','business_lead':'business_lead_id','customer':'customer_id'}
        column=columns[kind]
        with get_connection() as conn:
            changed=conn.execute(f'''UPDATE customer_email_interactions SET {column}=%s,match_status='matched'
                WHERE id=%s AND actor_userid=%s AND mailbox=%s AND lead_id IS NULL AND business_lead_id IS NULL AND customer_id IS NULL''',
                (target,row['id'],row['actor_userid'],row['mailbox']))
            if changed.rowcount!=1:raise ValueError('mail_target_changed')
        row[column]=target
    def rows(self,actor,mailbox,limit):
        since=datetime.fromisoformat(os.environ['UTIDE_MAIL_CRM_SINCE'])
        if since.tzinfo is None:raise ValueError('CRM since requires timezone')
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""SELECT cei.*,l.prospect_id,l.evidence AS link_evidence
                FROM customer_email_interactions cei
                LEFT JOIN mail_prospect_links l ON l.interaction_id=cei.id AND l.state='linked'
                WHERE cei.actor_userid=%s AND cei.mailbox=%s
                AND COALESCE(cei.sent_at,cei.received_at,cei.created_at)>=%s
                AND (
                  COALESCE(cei.raw_data->'mail_crm_projection'->>'state','pending') = ANY(%s)
                  OR (cei.raw_data->'mail_crm_projection'->>'state'='needs_review'
                      AND cei.raw_data->'mail_crm_projection'->>'retry'='true')
                )
                ORDER BY cei.id LIMIT %s""",(actor,mailbox,since,list(PROJECTION_STATES),limit))
            return [dict(row) for row in cur.fetchall()]
    @contextmanager
    def guard(self,key):
        with get_connection() as conn:
            conn.execute('SELECT pg_advisory_lock(hashtextextended(%s,0))',('mail-crm:'+key,));conn.commit()
            try:yield
            finally:conn.execute('SELECT pg_advisory_unlock(hashtextextended(%s,0))',('mail-crm:'+key,))
    def save(self,row,state,**extra):
        payload=dict(state=state,retry=False,at=time.time(),**extra)
        with get_connection() as conn:
            conn.execute("""UPDATE customer_email_interactions SET raw_data=jsonb_set(COALESCE(raw_data,'{}'::jsonb),'{mail_crm_projection}',%s)
                WHERE id=%s AND actor_userid=%s AND mailbox=%s""",(Jsonb(payload),row['id'],row['actor_userid'],row['mailbox']))
    def uncertain(self,row):
        with get_connection() as conn:
            return bool(conn.execute("""SELECT 1 FROM customer_email_interactions WHERE actor_userid=%s AND mailbox=%s AND logical_key=%s
                AND raw_data->'mail_crm_projection'->>'state' IN ('creating','outcome_unknown') LIMIT 1""",
                (row['actor_userid'],row['mailbox'],row.get('logical_key'))).fetchone())

    @staticmethod
    def requeue(actor,mailbox,ids):
        ids=list(dict.fromkeys(ids))
        if not ids or len(ids)>100 or any(type(value) is not int or value<1 for value in ids):
            raise ValueError('请明确提供1至100个有效邮件编号')
        with get_connection() as conn:
            changed=conn.execute("""UPDATE customer_email_interactions
                SET raw_data=jsonb_set(COALESCE(raw_data,'{}'::jsonb),'{mail_crm_projection,retry}','true'::jsonb)
                WHERE id=ANY(%s) AND actor_userid=%s AND mailbox=%s
                  AND raw_data->'mail_crm_projection'->>'state'='needs_review'
                RETURNING id""",(ids,actor,mailbox)).fetchall()
        return [row[0] for row in changed]

    @staticmethod
    def invalidate(conn,actor,mailbox,refs):
        """A new reply invalidates the already-synced row it answers."""
        values=[str(value) for value in (refs or []) if value]
        if not values:return 0
        return conn.execute("""UPDATE customer_email_interactions
            SET raw_data=jsonb_set(raw_data,'{mail_crm_projection,state}','"stale"'::jsonb)
            WHERE actor_userid=%s AND mailbox=%s AND direction='outbound'
              AND message_id=ANY(%s)
              AND raw_data->'mail_crm_projection'->>'state'='synced'""",
            (actor,mailbox,values)).rowcount

def sync_mail_crm(actor,limit=20):
    if os.getenv('UTIDE_MAIL_CRM_SYNC_ENABLED')!='1':return {'state':'disabled','synced':0}
    if actor not in (os.getenv('UTIDE_MAIL_CRM_USERS') or '').split(','):return {'state':'actor_not_enabled','synced':0}
    p=load_principal(actor)
    if not p:raise ValueError('mail_crm_identity_missing')
    p.require('mail:crm-sync','write',p.userid);mailbox=authorize_mail(actor,'read',p)
    sink=WeComMailSink();repo=ProjectionRepository();counts={}
    from app.mail.store import MailStore
    store=MailStore()
    for row in repo.rows(actor,mailbox,max(1,min(100,limit))):
        try:
            category=metadata(row).get('mail_classification')
            if category in ('security_notice','promotion'):raise ValueError('filtered_mail')
            if not any(row.get(key) for key in ('lead_id','business_lead_id','customer_id')) and not row.get('prospect_id'):
                kind,target=store.match(p,row.get('sender_email') or '',row.get('recipient_emails') or [],'sent' if row['direction']=='outbound' else 'received')
                if not kind and row.get('refs'):
                    with get_connection() as conn:kind,target=store.match_thread(conn,p,mailbox,row['refs'])
                if kind:
                    permitted=store.target_snapshot(p,kind,target)
                    allowed={p.userid}|({p.salesperson_id} if p.salesperson_id else set())
                    if permitted['owner'] not in allowed:raise ValueError('target_owner_changed')
                    repo.associate(row,kind,target)
            # Syncing mail does not create CRM entities or infer ownership.
            value=project(row,DB_CONFIG['dbname'],allow_unlinked=getattr(sink,'layout','legacy')=='workbench21')
            if value['target_kind']=='prospect':
                with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
                    cur.execute('SELECT * FROM mail_prospects WHERE id=%s',(int(value['target_id']),))
                    prospect=cur.fetchone()
                    if not prospect:raise ValueError('prospect_missing')
                    if prospect['created_by']!=p.userid and prospect['owner_userid']!=p.userid and not p.all('crm','read'):
                        raise ValueError('prospect_not_visible')
                    value['company']=prospect.get('company_name') or ''
                    value['owner_userid']=prospect.get('owner_userid') or ''
                    cur.execute('''SELECT contact_name,email FROM mail_prospect_contacts
                        WHERE prospect_id=%s ORDER BY id''',(prospect['id'],))
                    contacts=cur.fetchall()
                    to_addresses=[item.strip().casefold() for item in (value['recipients'] or '').split(',') if item.strip()]
                    names=[item['contact_name'] or item['email'] for item in contacts
                           if item['email'] in to_addresses or item['email']==(row.get('sender_email') or '').casefold()]
                    value['contact']='; '.join(name for name in names if name) or None
                # Freeze the advice version captured when this mail was linked;
                # later scoring results must not silently rewrite a sent row.
                evidence=row.get('link_evidence') or {}
                if isinstance(evidence,dict):
                    value['development_advice']=evidence.get('advice_text') or None
                    value['score_result_version']=evidence.get('advice_result_id') or None
            elif value['target_kind']!='unlinked':
                target=store.target_snapshot(p,value['target_kind'],int(value['target_id']))
                if target['owner'] not in ({p.userid}|({p.salesperson_id} if p.salesperson_id else set())):raise ValueError('target_owner_changed')
                value['company']=target.get('company_name') or ''
                value['owner_userid']=target.get('owner') or ''
            value=repo.enrich(row,value)
            if not getattr(sink,'extra_fields',{}) and (value.get('development_advice') or value.get('score_result_version')):
                # Keep the original 21 columns working; report the advice column gap.
                counts['advice_not_synced']=counts.get('advice_not_synced',0)+1
            values=sink.values(value)
        except Exception as error:
            repo.save(row,'needs_review',reason=error_code(error))
            counts['needs_review']=counts.get('needs_review',0)+1;continue
        with repo.guard(value['record_no']):
            matches=sink.lookup(value['record_no'])
            if len(matches)>1:repo.save(row,'needs_review');continue
            if not matches and repo.uncertain(row):repo.save(row,'needs_review');continue
            fresh=load_principal(actor)
            if not fresh or authorize_mail(actor,'read',fresh)!=mailbox:raise ValueError('mail_crm_identity_changed')
            fresh.require('mail:crm-sync','write',fresh.userid)
            if value['target_kind'] not in ('unlinked',):
                target=store.target_snapshot(fresh,value['target_kind'],int(value['target_id'])) if value['target_kind']!='prospect' else None
                if target and target['owner'] not in ({fresh.userid}|({fresh.salesperson_id} if fresh.salesperson_id else set())):raise ValueError('mail_crm_owner_changed')
            repo.save(row,'creating')
            try:
                record=sink.write(matches[0]['record_id'] if matches else None,values)
                verified=sink.lookup(value['record_no'])
                if len(verified)!=1 or verified[0]['record_id']!=record or not sink.verify(verified[0],value):raise ValueError('mail_crm_readback_failed')
                repo.save(row,'synced',record_id=record,record_no=value['record_no']);counts['synced']=counts.get('synced',0)+1
            except Exception:
                repo.save(row,'outcome_unknown');counts['outcome_unknown']=counts.get('outcome_unknown',0)+1
    return {'state':'completed','counts':counts}


def error_code(error):
    """Actionable, non-sensitive reason for a needs_review row."""
    text=str(error).strip()
    if isinstance(error,ValueError) and text and len(text)<=300 and '\n' not in text:
        return text
    return type(error).__name__
