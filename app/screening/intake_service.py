"""Interactive AI lead intake using the existing roster confirmation store."""
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.db import get_connection
from app.access_control import load_principal
from app.mail.accounts import authorize_mail
from app.screening.intake import check_external_address, check_mail_evidence, normalize_record, partition_contacts


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class ScreeningIntakeService:
    def __init__(self, connect=get_connection, principal_loader=load_principal):
        self.connect, self.principal_loader = connect, principal_loader

    def preview_file(self, principal, action):
        from app.document_files import FileService
        from app.mail.roster_xlsx import analyze
        from uuid import UUID
        principal.require('ai_crm','write',principal.userid)
        UUID(action.file_id)
        files=FileService()
        meta,content=files.read_source(principal.userid,action.file_id)
        if meta.get('file_type')!='xlsx':raise ValueError('AI线索名单仅支持XLSX；请上传支持的格式')
        result=analyze(content,meta['filename'],{'mapping_hints':action.mapping_hints,
            'same_name_policy':action.same_name_policy,'source_name':action.source_name})
        if result['mapping_needed']:
            return {'type':'result','state':'mapping_needed','target_kind':'ai_lead',
                    'mapping_needed':result['mapping_needed'],'sheets':result['structure']}
        if result['conflicts']:
            return {'type':'result','state':'same_name_conflict','target_kind':'ai_lead',
                    'conflicts':result['conflicts'],'message':'请核对同名主体及明确合并范围；本次未生成凭证。'}
        records=[]
        for row in result['rows']:
            if row['state'] in ('failed','skipped'):
                return {'type':'result','state':'needs_clarification','target_kind':'ai_lead',
                        'message':'部分公司行未通过校验，请核对后重新预览；本次没有写入。','row':row}
            record=dict(row)
            record['source']=action.source_name or '; '.join(str(s.get('source_name') or s.get('source_id') or '') for s in row.get('sources',[]))
            # A model/user may supply explicit per-row contact classification only;
            # it must retain the original contact fields and cannot replace them.
            kinds=(getattr(action,'contact_kinds',{}) or {}).get(str(row.get('external_code') or row['company_name']),{})
            record['contacts']=[{**c,**({'kind':kinds[c.get('email')]} if c.get('email') in kinds else {})} for c in row.get('contacts',[])]
            record['file_origin']={'file_id':action.file_id,'sha256':result['file_sha256'],
                'filename':meta['filename'],'sheet':row['sheet'],'row':row['row']}
            record['workbook_details']=result['details']
            records.append(record)
        try:
            return self.preview(principal,records)
        except ValueError as error:
            if '公共邮箱还是个人' not in str(error):raise
            return {'type':'result','state':'needs_clarification','target_kind':'ai_lead',
                    'message':str(error),'contacts_to_classify':[{'company_name':r['company_name'],
                    'emails':[c.get('email') for c in r['contacts'] if not(c.get('name') or c.get('contact_name') or c.get('kind'))]} for r in records]}

    def owns_confirmation(self, actor, token='', batch=''):
        with self.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            if token:
                cur.execute("SELECT payload FROM mail_prospect_previews WHERE token_hash=%s AND actor_userid=%s",
                            (hashlib.sha256(token.encode()).hexdigest(), actor))
                row=cur.fetchone()
                return bool(row and (row['payload'] or {}).get('target_kind')=='ai_lead')
            # Target stays in the existing preview payload; no new column/table.
            cur.execute("SELECT payload FROM mail_prospect_previews WHERE payload->>'batch_code'=%s AND actor_userid=%s ORDER BY created_at DESC LIMIT 1",(batch,actor))
            row=cur.fetchone()
            return bool(row and (row['payload'] or {}).get('target_kind')=='ai_lead')

    def preview(self, principal, records, *, trusted_legacy=False):
        principal.require('ai_crm','write',principal.userid)
        if not records or len(records)>200:
            raise ValueError('请提供1至200家公司；未生成预览')
        if not trusted_legacy and any('legacy' in row for row in records):
            raise ValueError('普通录入不能提交迁移身份或快照；请使用服务端原批次迁移预览')
        rows=[normalize_record(row) for row in records]
        names=[row['company_name'].casefold() for row in rows]
        if len(names)!=len(set(names)):
            raise ValueError('名单存在同名公司，请确认主体及合并范围后重新预览')
        batch='MI-AI-'+secrets.token_hex(12)
        token='ri.'+secrets.token_hex(16)
        expires=datetime.now(timezone.utc)+timedelta(minutes=30)
        plan={'target_kind':'ai_lead','rows':rows}
        scope={'target_kind':'ai_lead','batch_code':batch,'plan_hash':digest(plan)}
        with self.connect() as conn,conn.cursor(row_factory=dict_row) as cur:
            # Name equality is a candidate, not permission to merge.
            cur.execute("SELECT count(*) AS n FROM lead_screening_results WHERE lower(btrim(company_name))=ANY(%s)",(names,))
            if cur.fetchone()['n']:
                raise ValueError('名单存在已有同名线索，请先核对原线索及负责人；本次未新增或合并')
            cur.execute('''INSERT INTO mail_import_batches(batch_code,actor_userid,file_sha256,filename,
                row_count,mapping_hash,options_hash,plan_hash,plan) VALUES(%s,%s,%s,'Agent录入',%s,%s,%s,%s,%s)''',
                (batch,principal.userid,digest(records),len(rows),digest('structured'),digest('ai_lead'),digest(plan),Jsonb(plan)))
            cur.execute('''INSERT INTO mail_prospect_previews(token_hash,actor_userid,operation,scope_hash,payload,expires_at)
                VALUES(%s,%s,'import_roster',%s,%s,%s)''',
                (hashlib.sha256(token.encode()).hexdigest(),principal.userid,digest(plan),Jsonb(scope),expires))
        return {'type':'result','state':'roster_preview','target_kind':'ai_lead','batch_code':batch,
                'confirmation_token':token,'scope_hash':digest(plan),'expires_at':expires.isoformat(),
                'preview':{'summary':{'objects_new':len(rows),'objects_reuse':0,'rows_total':len(rows),
                   'contacts_total':sum(len(r['contacts']) for r in rows),'rows_failed':0,'rows_needs_review':0},'rows':rows},
                'message':'仅预览AI线索录入：公司主记录一条，主记录仅填写已提供的公共邮箱，个人联系人分别保存。'}

    def confirm(self, principal, token):
        fresh=self.principal_loader(principal.userid)
        fresh.require('ai_crm','write',fresh.userid)
        key=hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as conn,conn.cursor(row_factory=dict_row) as cur:
            self._locked_authorization(cur, fresh.userid)
            cur.execute('SELECT * FROM mail_prospect_previews WHERE token_hash=%s AND actor_userid=%s FOR UPDATE',(key,fresh.userid))
            preview=cur.fetchone()
            if not preview or (preview['payload'] or {}).get('target_kind')!='ai_lead':
                raise ValueError('未找到本人的AI线索预览；未写入')
            if preview['state']=='confirmed':return {'type':'result','state':'already_confirmed','result':preview['result']}
            if preview['state']!='pending' or preview['expires_at']<=datetime.now(timezone.utc):
                raise ValueError('预览已取消或过期，请重新预览；未写入')
            scope=preview['payload']
            cur.execute('SELECT * FROM mail_import_batches WHERE batch_code=%s AND actor_userid=%s FOR UPDATE',(scope['batch_code'],fresh.userid))
            batch=cur.fetchone()
            if not batch or (batch['plan'] or {}).get('target_kind')!='ai_lead' or batch['state']!='preview' or digest(batch['plan'])!=scope['plan_hash']:
                raise ValueError('录入目标、状态或计划已变化，请重新预览；未写入')
            results=[]
            # Serialize competing AI intake and recheck duplicates inside transaction.
            cur.execute('SELECT pg_advisory_xact_lock(6182026111902)')
            followup = batch['plan'].get('operation') == 'followup'
            if followup:
                from app.screening.followup import apply_plan
                results = apply_plan(cur, fresh, batch['plan'])
            for index,row in enumerate(() if followup else batch['plan']['rows'],1):
                cur.execute('SELECT 1 FROM lead_screening_results WHERE lower(btrim(company_name))=%s',(row['company_name'].casefold(),))
                if cur.fetchone():raise ValueError('预览后已出现同名线索；请核对后重新预览，整批未写入')
                cur.execute("SELECT nextval(pg_get_serial_sequence('lead_screening_results','id')) AS id")
                identifier=cur.fetchone()['id']
                code=f'LS-{identifier:06d}'
                # Keep this row out of the legacy lead sync entirely. The new
                # target owns its own journal; sync_status is not a target binding.
                public = row.get('primary_contact') or {}
                if public.get('kind') != 'company_public':
                    public = {}
                cur.execute('''INSERT INTO lead_screening_results(id,screening_id,company_name,source,contact_name,contact_email,screened_at,sync_status)
                    VALUES(%s,%s,%s,%s,NULL,%s,NULL,'ai_lead_intake')''',
                    (identifier,code,row['company_name'],row['source'],public.get('email')))
                cur.execute('''INSERT INTO mail_import_rows(batch_code,sheet,row_number,kind,state,payload)
                    VALUES(%s,'Agent',%s,'main','created',%s)''',
                    (batch['batch_code'],index,Jsonb({**row['original'],'screening_result_id':identifier,
                        'contacts':row['contacts'],'primary_contact':public or None})))
                results.append({'id':identifier,'screening_id':code,
                                'contacts':len(row['contacts'])})
            result={'batch_code':batch['batch_code'],'updated' if followup else 'created':len(results),
                    'items':results,'target_kind':'ai_lead'}
            cur.execute("UPDATE mail_import_batches SET state='imported',result=%s,confirmed_at=NOW(),updated_at=NOW() WHERE batch_code=%s",(Jsonb(result),batch['batch_code']))
            cur.execute("UPDATE mail_prospect_previews SET state='confirmed',result=%s,updated_at=NOW() WHERE token_hash=%s",(Jsonb(result),key))
        return {'type':'result','state':'roster_imported',**result}

    def auto_create_from_mail(self, principal, mail_id, *, company_name,
                              company_quote, contact_name, contact_email,
                              message_id=None, exclude_addresses=(), contact_kind='person',
                              evidence=None, source='邮件往来', referred_contacts=(), allow_email_only=False, use_verified_domain=False):
        """Auto-archive one lead when the mail itself carries explicit evidence.

        No human confirmation, so every guard is rechecked inside the write
        transaction: account write grant, mail ownership, verbatim company
        evidence, external address, duplicate company and concurrent intake.
        Contact detail is kept in the existing import-row payload. A company
        public mailbox is also eligible for the main contact email column.
        """
        fresh = self.principal_loader(principal.userid)
        fresh.require('ai_crm','write',fresh.userid)
        company = str(company_name or '').strip()
        quote = str(company_quote or '').strip()
        address = str(contact_email or '').strip().lower()
        person = str(contact_name or '').strip()
        domain_evidence = None
        if use_verified_domain:
            from app.mail.verified_domains import verified_company
            domain_evidence = verified_company(address)
            if not domain_evidence or company != domain_evidence['company']:
                raise ValueError('No verified domain evidence for this company')
        if not (company and (quote or domain_evidence) and address) or (contact_kind == 'person' and not person and not allow_email_only):
            raise ValueError('缺少公司名称、原文依据或所需联系人资料；未写入')
        public, people = partition_contacts([{
            'name': person, 'email': address, 'kind': contact_kind,
            'source_mail_id': mail_id,
        }])
        primary_contact = (public + people)[0]
        referrals_public, referrals_people = partition_contacts(list(referred_contacts))
        contacts = public + people + referrals_public + referrals_people
        if len({item['contact_id'] for item in contacts}) != len(contacts):
            raise ValueError('Duplicate contact evidence')
        with self.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            self._locked_authorization(cur, fresh.userid)
            cur.execute('''SELECT id,actor_userid,mailbox,direction,sender_email,
                recipient_emails,body_text,subject,message_id,lead_id,
                event_kind,sent_at,customer_id,business_lead_id
                FROM customer_email_interactions WHERE id=%s FOR UPDATE''', (mail_id,))
            mail = cur.fetchone()
            if not mail or mail['actor_userid'] != fresh.userid:
                raise ValueError('邮件不存在或不属于当前账号；未写入')
            mailbox = authorize_mail(fresh.userid, 'read', fresh)
            if mailbox.casefold() != mail['mailbox'].strip().casefold():
                raise ValueError('邮件不属于当前绑定邮箱；未写入')
            if (mail['direction'] != 'outbound' or mail['event_kind'] != 'sent'
                    or not mail['sent_at'] or mail['customer_id'] or mail['business_lead_id']):
                raise ValueError('邮件不是可独立关联的已发送邮件；未写入')
            if message_id and mail['message_id'] != message_id:
                raise ValueError('邮件Message-ID已变化；未写入')
            if domain_evidence:
                from app.mail.business_screening import is_external
                external = check_external_address(mail, address, exclude_addresses)
                if [item for item in external if is_external(item, mailbox)] != [address]:
                    raise ValueError('Verified domain intake requires a single external recipient')
            else:
                check_mail_evidence(dict(mail), company, quote, address, exclude_addresses)
            # Serialize with the interactive intake path and recheck duplicates.
            cur.execute('SELECT pg_advisory_xact_lock(6182026111902)')
            cur.execute('''SELECT id,screening_id,contact_email FROM lead_screening_results
                WHERE lower(btrim(company_name))=lower(btrim(%s)) ORDER BY id''', (company,))
            matches = cur.fetchall()
            if len(matches) > 1:
                raise ValueError('同名线索多条，留待核对；未写入')
            if mail['lead_id']:
                if len(matches) == 1 and matches[0]['id'] == mail['lead_id']:
                    return {'type': 'result', 'state': 'already_linked', 'created': 0,
                            'lead_id': mail['lead_id'], 'screening_id': matches[0]['screening_id'],
                            'mail_linked': True, 'target_kind': 'ai_lead'}
                raise ValueError('邮件已关联其他线索；未写入')
            if referred_contacts:
                body = mail.get('body_text') or ''
                for referral in referred_contacts:
                    cited = referral.get('quote') or ''
                    if not cited or cited not in body:
                        raise ValueError('Referral evidence changed')
            if domain_evidence:
                cur.execute('''SELECT id FROM lead_screening_results
                    WHERE EXISTS (
                        SELECT 1 FROM unnest(%s::text[]) AS a(name)
                        WHERE regexp_replace(lower(company_name),'[^a-z0-9]+','','g')
                              LIKE regexp_replace(lower(a.name),'[^a-z0-9]+','','g') || '%%'
                    ) OR regexp_replace(split_part(regexp_replace(
                        lower(btrim(company_website)), '^https?://', ''
                    ), '/', 1), '^www[.]', '')=%s
                    LIMIT 1''', ([company, *domain_evidence['aliases']], address.rpartition('@')[2]))
                if cur.fetchone():
                    raise ValueError('域名或公司别名已有线索，需核对后复用；未新建')
            created = 0
            if matches:
                if (evidence or {}).get('identity_rule'):
                    raise ValueError('同名线索需经确定性邮箱匹配后复用；未写入')
                if (matches[0]['contact_email'] or '').strip().casefold() != address:
                    raise ValueError('同名线索缺少独立邮箱证据，留待核对；未写入')
                identifier, code = matches[0]['id'], matches[0]['screening_id']
                state = 'reused'
            else:
                if public or allow_email_only or (evidence or {}).get('identity_rule'):
                    cur.execute("""SELECT id FROM lead_screening_results
                        WHERE regexp_replace(lower(company_name),'[^a-z0-9]+','','g')
                              LIKE regexp_replace(lower(%s),'[^a-z0-9]+','','g') || '%%'
                        LIMIT 1""", (company,))
                    if cur.fetchone():
                        raise ValueError('发现相近公司名称；请核对后复用，未新建')
                    cur.execute("""SELECT id FROM lead_screening_results l
                        WHERE lower(btrim(l.contact_email))=ANY(%s) OR EXISTS (
                            SELECT 1 FROM mail_import_rows r
                            JOIN mail_import_batches b USING (batch_code)
                            CROSS JOIN LATERAL jsonb_array_elements(CASE
                                WHEN jsonb_typeof(r.payload->'contacts')='array'
                                THEN r.payload->'contacts' ELSE '[]'::jsonb END) c
                            WHERE r.payload->>'screening_result_id'=l.id::text
                              AND r.kind='main' AND r.state='created'
                              AND b.plan->>'target_kind'='ai_lead'
                              AND b.state IN ('imported','partially_failed')
                              AND lower(btrim(c->>'email'))=ANY(%s)
                        ) LIMIT 1""", ([c['email'] for c in contacts if c['email']],) * 2)
                    if cur.fetchone():
                        raise ValueError('邮箱已存在于另一条线索；请核对公司归属，未新建')
                cur.execute("SELECT nextval(pg_get_serial_sequence('lead_screening_results','id')) AS id")
                identifier = cur.fetchone()['id']
                code = f'LS-{identifier:06d}'
                # screened_at is explicitly NULL: no score or screening happened.
                cur.execute('''INSERT INTO lead_screening_results
                    (id,screening_id,company_name,source,contact_name,contact_email,
                     contact_phone,screened_at,sync_status,outreach_status,
                     contacted_at,last_email_sent_at)
                    VALUES(%s,%s,%s,%s,NULL,%s,NULL,NULL,'ai_lead_intake','contacted',%s,%s)''',
                    (identifier, code, company, source, address if public else None,
                     mail['sent_at'], mail['sent_at']))
                created = 1
                state = 'created'
            batch = 'MI-AI-AUTO-' + secrets.token_hex(8)
            payload = {'company_name': company, 'contacts': contacts,
                       'screening_result_id': identifier, 'mail_id': mail_id,
                       'message_id': mail['message_id'],
                       'company_evidence': {'quote': quote, 'certainty': 'explicit'},
                       'contact_verified': False,
                       'evidence': evidence or {}, 'target_kind': 'ai_lead'}
            if domain_evidence:
                payload['company_evidence'] = {
                    'basis': 'verified_email_domain', 'domain': address.rpartition('@')[2],
                    'source_url': domain_evidence['source_url'], 'website': domain_evidence['website'],
                }
            plan = {'target_kind': 'ai_lead', 'mode': 'auto_from_mail', 'rows': [payload]}
            cur.execute('''INSERT INTO mail_import_batches
                (batch_code,actor_userid,file_sha256,filename,row_count,mapping_hash,
                 options_hash,plan_hash,plan,state,confirmed_at)
                VALUES(%s,%s,%s,'邮件自动建档',1,%s,%s,%s,%s,'imported',NOW())''',
                (batch, fresh.userid, digest(payload), digest('mail'),
                 digest('auto'), digest(plan), Jsonb(plan)))
            cur.execute('''INSERT INTO mail_import_rows
                (batch_code,sheet,row_number,kind,state,payload)
                VALUES(%s,'Mail',1,'main',%s,%s)''', (batch, state, Jsonb(payload)))
            link = {'lead_id': identifier, 'screening_id': code,
                    'basis': 'company_quote+exact_email', 'auto': True,
                    'company_quote': quote, 'matched_address': address,
                    'contact_verified': False, 'mail_id': mail_id,
                    'message_id': mail['message_id'],
                    'confirmed_at': datetime.now(timezone.utc).isoformat(),
                    'source': 'auto_intake_from_mail'}
            if domain_evidence:
                link['basis'] = 'verified_email_domain'
                link['company_evidence'] = payload['company_evidence']
                link.pop('company_quote')
            if created:
                link['contact_id'] = primary_contact['contact_id']
                if (evidence or {}).get('identity_rule'):
                    link['identity_rule'] = evidence['identity_rule']
                if (evidence or {}).get('public_mail_rule') == 'company_salutation_domain_v1':
                    link['public_mail_rule'] = 'company_salutation_domain_v1'
            cur.execute('''UPDATE customer_email_interactions
                SET lead_id=%s,match_status='auto_confirmed',
                    raw_data=jsonb_set(COALESCE(raw_data,'{}'::jsonb),'{mail_lead_link}',%s),
                    updated_at=NOW()
                WHERE id=%s AND actor_userid=%s AND mailbox=%s AND lead_id IS NULL''',
                (identifier, Jsonb(link), mail_id, fresh.userid, mail['mailbox']))
            if cur.rowcount != 1:
                raise ValueError('邮件关联失败；整笔回滚')
        return {'type': 'result', 'state': state, 'lead_id': identifier,
                'screening_id': code, 'created': created, 'batch_code': batch,
                'mail_linked': True, 'target_kind': 'ai_lead'}

    def cancel(self, principal, batch):
        fresh=self.principal_loader(principal.userid)
        fresh.require('ai_crm','write',fresh.userid)
        with self.connect() as conn,conn.cursor(row_factory=dict_row) as cur:
            self._locked_authorization(cur, fresh.userid)
            cur.execute("SELECT * FROM mail_prospect_previews WHERE actor_userid=%s AND payload->>'batch_code'=%s ORDER BY token_hash FOR UPDATE",(fresh.userid,batch))
            previews=cur.fetchall()
            if not previews or any(p['payload'].get('target_kind')!='ai_lead' for p in previews):raise ValueError('未找到本人的AI线索预览')
            cur.execute("SELECT state FROM mail_import_batches WHERE batch_code=%s AND actor_userid=%s AND plan->>'target_kind'='ai_lead' FOR UPDATE",(batch,fresh.userid))
            current=cur.fetchone()
            if not current:raise ValueError('未找到本人的AI线索批次')
            if current['state'] in ('imported','partially_failed'):
                return {'type':'result','state':'already_processed','batch_code':batch,'message':'批次已保存，取消不会删除已有线索。'}
            cur.execute("UPDATE mail_prospect_previews SET state='cancelled',updated_at=NOW() WHERE actor_userid=%s AND payload->>'batch_code'=%s AND state='pending'",(fresh.userid,batch))
            cur.execute("UPDATE mail_import_batches SET state='cancelled',updated_at=NOW() WHERE batch_code=%s AND actor_userid=%s AND plan->>'target_kind'='ai_lead' AND state='preview'",(batch,fresh.userid))
        return {'type':'result','state':'roster_cancelled','batch_code':batch}

    @staticmethod
    def _locked_authorization(cur, actor):
        """Recheck identity and explicit write access inside the transaction."""
        from fastapi import HTTPException
        cur.execute('SELECT is_active FROM agent_users WHERE wecom_userid=%s',(actor,))
        user=cur.fetchone()
        if not user or not user['is_active']:raise HTTPException(403,'账号已停用；本次未写入')
        cur.execute("SELECT scope FROM user_resource_permissions WHERE wecom_userid=%s AND resource='ai_crm'",(actor,))
        if not any(row['scope'] in ('write_own','write_all','admin') for row in cur.fetchall()):
            raise HTTPException(403,'缺少AI线索写入授权；本次未写入')
