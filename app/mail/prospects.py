"""邮件跟进工作台：待触达对象的预览确认、查重、关联与权威统计。

只写入待触达后台与邮件跟进表；不创建客户、线索、联系人、销售活动或商机。
模型抽取不是事实，也不是写入或发送授权；确认令牌由后端签发并绑定本人。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from app.access_control import audit, load_principal
from app.db import get_connection
from app.mail.advice import (AdviceError, FIELD_TITLES as ADVICE_TITLES, advice_cells,
                             advice_remote_conflicts, merge_advice_evidence,
                             normalize_advice, plan_advice_import,
                             render_development_advice)
from app.mail.addresses import outbound_recipients
from app.mail.sources import canonical_source, canonical_sources

STATUSES = ('待触达', '待回复', '待处理回复', '跟进中', '已结束')
MANUAL_STATUSES = ('跟进中', '已结束')
PREVIEW_TTL = timedelta(minutes=30)
TOKEN_RE = re.compile(r'^pp\.[0-9a-f]{32}$')
EMAIL_RE = re.compile(r'^[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+$')
UPDATE_FIELDS = {'company_name', 'source_id', 'source_ref', 'import_batch_id',
                 'experiment_batch_id', 'processing_status', 'development_advice'}


def current_development_advice(row):
    manual = (row.get('extended_data') or {}).get('manual_development_advice') or {}
    return manual.get('text') or (row.get('score_snapshot') or {}).get('next_action') or ''


def company_key(value):
    """Ignore case, spaces and punctuation when comparing company names."""
    return re.sub(r'[\W_]+', '', str(value or '').casefold())


def email_key(value):
    return str(value or '').strip().casefold()


class ProspectContact(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(default='', max_length=255)
    email: str = Field(default='', max_length=320)
    title: str = Field(default='', max_length=255)
    role: str = Field(default='', max_length=100)
    phone: str = Field(default='', max_length=100)
    verified: bool = False


class ProspectSource(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_id: str = Field(default='', max_length=200)
    source_name: str = Field(default='', max_length=200)
    source_ref: str = Field(default='', max_length=200)
    import_batch_id: str = Field(default='', max_length=200)


class ProspectAction(BaseModel):
    target_kind: str = Field(default="mail_prospect", pattern="^(mail_prospect|ai_lead)$")
    records: list[dict] = Field(default_factory=list, max_length=200)
    contact_kinds: dict[str, dict[str, str]] = Field(default_factory=dict)
    model_config = ConfigDict(extra='forbid')
    action: str
    operation: str | None = None
    prospect_code: str = Field(default='', max_length=40)
    company_name: str = Field(default='', max_length=255)
    contacts: list[ProspectContact] = Field(default_factory=list, max_length=50)
    source_id: str = Field(default='', max_length=200)
    source_name: str = Field(default='', max_length=200)
    sources: list[ProspectSource] = Field(default_factory=list, max_length=20)
    source_ref: str = Field(default='', max_length=200)
    import_batch_id: str = Field(default='', max_length=200)
    experiment_batch_id: str = Field(default='', max_length=200)
    source_names: list[str] = Field(default_factory=list, max_length=10)
    date_type: str = Field(default='', max_length=20)
    start_date: str = Field(default='', max_length=10)
    end_date: str = Field(default='', max_length=10)
    metrics: list[str] = Field(default_factory=list, max_length=20)
    evidence_note: str = Field(default='', max_length=2000)
    file_ref: str = Field(default='', max_length=300)
    file_id: str = Field(default='', max_length=36)
    mapping_hints: dict[str, dict] = Field(default_factory=dict)
    same_name_policy: str = Field(default='', max_length=10)
    existing_policy: str = Field(default='', max_length=10)
    fields: dict[str, str | None] = Field(default_factory=dict)
    q: str = Field(default='', max_length=200)
    status: str = Field(default='', max_length=20)
    limit: int = Field(default=20, ge=1, le=50)
    days: int = Field(default=90, ge=1, le=730)
    observation_days: int = Field(default=14, ge=1, le=365)
    mail_id: int | None = Field(default=None, ge=1)
    reason: str = Field(default='', max_length=2000)
    advice: dict | None = None
    confirmation_token: str | None = None


def normalize_contact(contact):
    value = contact.model_dump() if isinstance(contact, ProspectContact) else dict(contact)
    email = email_key(value.get('email'))
    if email and not EMAIL_RE.fullmatch(email):
        raise ValueError(f'邮箱格式无效：{value.get("email")}；请核对或留空')
    name = str(value.get('name') or '').strip()
    if not name and not email:
        raise ValueError('联系人至少需要姓名或邮箱；缺少时标注“联系人待补充”，不要编造')
    return {'contact_name': name, 'email': email, 'title': str(value.get('title') or '').strip(),
            'role': str(value.get('role') or '').strip(), 'phone': str(value.get('phone') or '').strip(),
            'verified': bool(value.get('verified'))}


def contact_key(item):
    return item['email'] or ('name:' + str(item.get('contact_name') or '').casefold())


def plan_preview(operation, company_name, contacts, fields, existing=None, sources=None):
    """Pure decision used before any preview row is stored."""
    contacts = [normalize_contact(item) for item in contacts]
    emails = [item['email'] for item in contacts if item['email']]
    if len(emails) != len(set(emails)):
        raise ValueError('同一次提交中存在重复联系人邮箱；请合并后重试')
    if operation == 'create':
        if not str(company_name).strip():
            raise ValueError('请补充公司名称；仅有联系人或邮箱不能确定待触达主体')
        if existing:
            current = {contact_key(item) for item in existing.get('contacts') or []}
            new = [item for item in contacts if contact_key(item) not in current]
            if not new:
                if sources:
                    return {'state': 'ready', 'reuse_prospect_code': existing['prospect_code'],
                            'message': f'同一归一化公司名称已存在（{existing["prospect_code"]}）；'
                                       '将复用原对象并追加来源标签，不新建公司/对象。'}
                return {'state': 'duplicate', 'prospect_code': existing['prospect_code'],
                        'message': '该公司已在待触达名单中；未重复写入。如需补充来源，请明确提供来源标签。'}
            return {'state': 'existing', 'requires_operation': 'append_contact',
                    'prospect_code': existing['prospect_code'], 'new_contacts': new,
                    'message': f'公司已存在（{existing["prospect_code"]}）；请确认仅追加上述新联系人，不重复建公司。'}
        return {'state': 'ready'}
    if operation == 'append_contact':
        if not existing:
            raise ValueError('追加联系人需要有效的待触达编号；请先查询原记录')
        if not contacts:
            raise ValueError('请至少提供一个新联系人；没有新联系人时不要重复提交')
        current = {contact_key(item) for item in existing.get('contacts') or []}
        new = [item for item in contacts if contact_key(item) not in current]
        if not new:
            return {'state': 'duplicate', 'prospect_code': existing['prospect_code'],
                    'message': '这些联系人已在该公司名下；未重复写入。'}
        return {'state': 'ready', 'prospect_code': existing['prospect_code'], 'new_contacts': new}
    if operation == 'update':
        if not existing:
            raise ValueError('更新待触达记录需要有效编号')
        if 'development_advice' in fields:
            value = fields['development_advice']
            if not isinstance(value, str) or not value.strip() or len(value) > 4000:
                raise ValueError('development_advice requires nonempty text up to 4000 characters')
        unknown = set(fields) - UPDATE_FIELDS
        if unknown:
            raise ValueError('不允许通过录入接口修改：' + '、'.join(sorted(unknown)))
        if 'processing_status' in fields and fields['processing_status'] not in MANUAL_STATUSES:
            raise ValueError('手动状态仅允许“跟进中”或“已结束”；其余状态由真实往来派生')
        fields = {key: ('' if value is None else value) for key, value in fields.items()}
        if 'company_name' in fields and not str(fields['company_name']).strip():
            raise ValueError('公司名称不能清空；如公司名称有误，请说明正确名称与依据')
        changes = {key: value for key, value in fields.items()
                   if str(value or '') != str((current_development_advice(existing) if key == 'development_advice' else existing.get(key)) or '')}
        if not changes:
            return {'state': 'no_change', 'prospect_code': existing['prospect_code'],
                    'message': '资料与当前记录一致，未生成写入预览。'}
        return {'state': 'ready', 'prospect_code': existing['prospect_code'], 'changes': changes}
    raise ValueError('未知的录入操作')


def can_see(principal, row):
    if principal.all('crm', 'read'):
        return True
    return row.get('created_by') == principal.userid or row.get('owner_userid') == principal.userid


def prospect_workbench_cells(prospect, contacts, owner_labels, advice=None,
                             advice_limit=None, version_limit=None):
    """Only display facts; no fake Message-ID, sender, time, reply or delivery."""
    names = [item.get('contact_name') or item.get('name') or '' for item in contacts]
    emails = [item.get('email') or '' for item in contacts]
    cells = {
        'record_id': prospect['prospect_code'],
        'company': prospect.get('company_name') or '',
        'contact': '; '.join(value for value in names if value),
        'recipients': '; '.join(value for value in emails if value),
        'processing_status': prospect.get('processing_status') or '待触达',
    }
    owner = prospect.get('owner_userid')
    if owner and owner_labels.get(owner):
        cells['owner'] = owner_labels[owner]
    if prospect.get('last_reply_at'):
        cells['reply_at'] = prospect['last_reply_at'].isoformat()
        cells['reply_sender'] = prospect.get('last_reply_sender') or ''
    if advice:
        limits = {}
        if advice_limit is not None:
            limits['advice_limit'] = advice_limit
        if version_limit is not None:
            limits['version_limit'] = version_limit
        cells.update(advice_cells(advice, **limits))
    return {key: value for key, value in cells.items() if value}


def requested_sources(action):
    """Normalize explicit source tags without inventing or merging subjects."""
    raw = [item.model_dump() for item in action.sources]
    if action.source_id or action.source_name:
        raw.insert(0, {'source_id': action.source_id, 'source_name': action.source_name,
                       'source_ref': action.source_ref,
                       'import_batch_id': action.import_batch_id})
    result, seen = [], set()
    for item in raw:
        source = canonical_source(item.get('source_id'), item.get('source_name'))
        if not source['source_id']:
            continue
        source_ref = str(item.get('source_ref') or '').strip()
        batch = str(item.get('import_batch_id') or '').strip()
        key = (source['source_id'], source_ref, batch)
        if key in seen:
            continue
        seen.add(key)
        result.append({**source, 'source_ref': source_ref, 'import_batch_id': batch})
    return result


def advice_from_row(row):
    """Map a stored advice row to the renderer's structured shape."""
    if not row:
        return None
    generated = row.get('generated_at')
    return {
        'result_id': row.get('result_id') or '',
        'rule_version': row.get('rule_version') or '',
        'grading_rule_version': row.get('grading_rule_version') or '',
        'generated_at': generated.isoformat() if hasattr(generated, 'isoformat') else str(generated or ''),
        'basis': row.get('basis') or [],
        'cooperation_hypothesis': {'text': row.get('cooperation_hypothesis') or '',
                                   'status': row.get('hypothesis_status') or 'unconfirmed'},
        'verification_questions': row.get('verification_questions') or [],
        'suggested_action': row.get('suggested_action') or {},
        'progression_conditions': row.get('progression_conditions') or [],
        'sources': row.get('sources') or [],
    }


class ProspectService:
    def __init__(self, connect=get_connection, principal_loader=load_principal):
        self.connect = connect
        self.principal_loader = principal_loader

    # ---------- queries ----------
    def _existing(self, cur, code):
        cur.execute('SELECT * FROM mail_prospects WHERE prospect_code=%s', (code,))
        row = cur.fetchone()
        if not row:
            raise ValueError(f'未找到待触达记录 {code}；请先查询确认编号')
        row = dict(row)
        cur.execute('SELECT * FROM mail_prospect_contacts WHERE prospect_id=%s ORDER BY id', (row['id'],))
        row['contacts'] = [dict(item) for item in cur.fetchall()]
        return row

    def _existing_by_company(self, cur, key):
        cur.execute('SELECT * FROM mail_prospects WHERE company_key=%s', (key,))
        row = cur.fetchone()
        if not row:
            return None
        row = dict(row)
        cur.execute('SELECT * FROM mail_prospect_contacts WHERE prospect_id=%s ORDER BY id', (row['id'],))
        row['contacts'] = [dict(item) for item in cur.fetchall()]
        return row

    @staticmethod
    def _latest_advice(cur, prospect_id):
        # to_regclass avoids aborting an in-flight write transaction when 032
        # has not been applied; the original 21 columns must keep working.
        cur.execute("SELECT to_regclass('mail_prospect_advice') AS name")
        if not cur.fetchone()['name']:
            return None
        cur.execute('''SELECT result_id,rule_version,grading_rule_version,generated_at,basis,
                cooperation_hypothesis,hypothesis_status,verification_questions,suggested_action,
                progression_conditions,sources,fingerprint
            FROM mail_prospect_advice WHERE prospect_id=%s
            ORDER BY generated_at DESC,id DESC LIMIT 1''', (prospect_id,))
        row = cur.fetchone()
        return advice_from_row(dict(row) if row else None)

    def _advisories(self, principal, cur, payload, existing=None):
        result = {'ambiguous_emails': [], 'crm_candidates': []}
        emails = [item['email'] for item in payload.get('contacts') or [] if item.get('email')]
        if emails:
            cur.execute('''SELECT DISTINCT p.prospect_code,p.company_name FROM mail_prospects p
                JOIN mail_prospect_contacts c ON c.prospect_id=p.id
                WHERE c.email=ANY(%s) AND (%s::bigint IS NULL OR p.id<>%s)
                AND (p.created_by=%s OR p.owner_userid=%s OR %s)
                LIMIT 10''', (emails, existing['id'] if existing else None,
                              existing['id'] if existing else None, principal.userid,
                              principal.userid, bool(principal.all('crm', 'read'))))
            result['ambiguous_emails'] = [dict(row) for row in cur.fetchall()]
        try:
            owner = principal.scope('crm', 'read')
            cur.execute('''SELECT id,customer_name FROM customers
                WHERE LOWER(BTRIM(customer_name))=LOWER(BTRIM(%s))
                AND (%s::text IS NULL OR salesperson_userid=%s) LIMIT 5''',
                (payload.get('company_name') or '', owner, owner))
            result['crm_candidates'] = [dict(row) for row in cur.fetchall()]
        except Exception:
            result['crm_candidates'] = []
        return result

    # ---------- preview / confirm ----------
    def preview(self, principal, action):
        if action.operation not in ('create', 'append_contact', 'update'):
            raise ValueError('请明确本次是新建、追加联系人或更新资料')
        if action.operation == 'create' and action.prospect_code:
            raise ValueError('新建操作不应携带原记录编号；请改用追加联系人或更新')
        with self.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            existing = None
            if action.prospect_code:
                existing = self._existing(cur, action.prospect_code)
            elif action.operation == 'create' and action.company_name:
                existing = self._existing_by_company(cur, company_key(action.company_name))
            if existing and not can_see(principal, existing):
                # Do not reveal whether another salesperson already owns this company.
                raise ValueError('该公司名称已被其他销售使用或无权访问；请让管理员核对主体和负责人，'
                                 '不要重复新建公司')
            if action.operation != 'create':
                if not existing:
                    raise ValueError('追加联系人或更新必须提供待触达编号')
                if action.operation == 'update' and not action.reason and not action.evidence_note:
                    raise ValueError('更新来源、批次或状态时必须说明依据，便于追溯')
            sources = requested_sources(action)
            plan = plan_preview(action.operation, action.company_name, action.contacts,
                                action.fields, existing, sources=sources)
            if plan['state'] != 'ready':
                return {'type': 'result', 'state': plan['state'], **plan}
            reuse_code = plan.get('reuse_prospect_code') or ''
            payload = {
                'operation': action.operation,
                'prospect_code': action.prospect_code or reuse_code,
                'reuse_prospect_code': reuse_code,
                'company_name': (action.company_name or (existing or {}).get('company_name') or '').strip(),
                'company_key': company_key(action.company_name or (existing or {}).get('company_name')),
                'contacts': [normalize_contact(item) for item in
                             (plan.get('new_contacts') or [] if action.operation != 'create' else action.contacts)],
                'source_id': action.source_id or (existing or {}).get('source_id') or '',
                'source_ref': action.source_ref or (existing or {}).get('source_ref') or '',
                'import_batch_id': action.import_batch_id or (existing or {}).get('import_batch_id') or '',
                'experiment_batch_id': action.experiment_batch_id or (existing or {}).get('experiment_batch_id') or '',
                'sources': requested_sources(action),
                'evidence': {'note': action.evidence_note or action.reason, 'file_ref': action.file_ref,
                             'origin': 'agent_intake'},
                'changes': plan.get('changes') or {},
                'expected_revision': (existing or {}).get('revision'),
            }
            advisory = self._advisories(principal, cur, payload, existing)
            scope_hash = hashlib.sha256(json.dumps(payload, sort_keys=True,
                                                   ensure_ascii=False).encode()).hexdigest()
            token = 'pp.' + uuid.uuid4().hex
            digest = hashlib.sha256(token.encode()).hexdigest()
            expires = datetime.now(timezone.utc) + PREVIEW_TTL
            cur.execute('''INSERT INTO mail_prospect_previews
                (token_hash,actor_userid,operation,scope_hash,payload,expires_at)
                VALUES (%s,%s,%s,%s,%s,%s)''',
                (digest, principal.userid, action.operation, scope_hash, Jsonb(payload), expires))
        return {'type': 'result', 'state': 'prospect_preview', 'confirmation_token': token,
                'scope_hash': scope_hash, 'expires_at': expires.isoformat(),
                'preview': {'operation': action.operation, 'prospect_code': payload['prospect_code'],
                            'reuse_prospect_code': payload.get('reuse_prospect_code') or '',
                            'company_name': payload['company_name'],
                            'contacts': payload['contacts'],
                            'source_id': payload['source_id'],
                            'sources': payload['sources'],
                            'experiment_batch_id': payload['experiment_batch_id'],
                            'changes': payload['changes']},
                'advisories': advisory,
                'message': (f'同一归一化公司名称已存在（{reuse_code}）；确认后将复用该对象并追加来源标签，'
                            '不新建对象。本次预览尚未写入，也不创建CRM对象或发送邮件。'
                            if reuse_code else
                            '待触达资料预览，尚未写入。确认只授权写入本表，不创建CRM对象，也不发送邮件。')}

    def confirm(self, principal, token):
        if not TOKEN_RE.fullmatch(str(token or '')):
            raise ValueError('确认令牌格式无效；请重新预览')
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM mail_prospect_previews WHERE token_hash=%s FOR UPDATE', (digest,))
            preview = cur.fetchone()
            if not preview or preview['actor_userid'] != principal.userid:
                raise ValueError('未找到本人的待触达预览；请重新预览')
            if preview['state'] == 'confirmed':
                return {'type': 'result', 'state': 'already_confirmed',
                        'result': preview.get('result') or {}, 'message': '该预览已确认，未重复写入。'}
            if preview['state'] == 'cancelled':
                raise ValueError('该预览已取消或过期；请重新核对')
            if preview['expires_at'] <= datetime.now(timezone.utc):
                cur.execute("UPDATE mail_prospect_previews SET state='cancelled',updated_at=NOW() WHERE token_hash=%s",
                            (digest,))
                raise ValueError('预览已过期，请重新核对；未写入')
            payload = preview['payload']
            operation = preview['operation']
            if operation in ('create', 'append_contact'):
                cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',
                            ('mail-prospect:' + payload['company_key'],))
            reuse_code = payload.get('reuse_prospect_code') or ''
            if operation == 'create' and reuse_code:
                existing = self._existing(cur, reuse_code)
                if not can_see(principal, existing):
                    raise ValueError('原待触达记录无权访问；未新建，也未追加来源')
                prospect_id, code = existing['id'], existing['prospect_code']
                action_name = 'source_reused'
            elif operation == 'create':
                cur.execute('SELECT id,prospect_code FROM mail_prospects WHERE company_key=%s',
                            (payload['company_key'],))
                clash = cur.fetchone()
                if clash:
                    result = {'result': 'duplicate', 'prospect_code': clash['prospect_code']}
                    cur.execute('''UPDATE mail_prospect_previews SET state='confirmed',result=%s,updated_at=NOW()
                        WHERE token_hash=%s''', (Jsonb(result), digest))
                    return {'type': 'result', 'state': 'duplicate', **result,
                            'message': '该公司已在待触达名单中；未重复写入。如需补充来源，请明确提供来源标签。'}
                cur.execute("SELECT nextval('mail_prospect_seq')")
                identifier = cur.fetchone()['nextval']
                code = f"MP-{datetime.now(timezone.utc):%Y%m%d}-{identifier:06d}"
                evidence = dict(payload['evidence'], prospect_code=code, created_by=principal.userid)
                cur.execute('''INSERT INTO mail_prospects
                    (id,prospect_code,company_name,company_key,created_by,source_id,source_ref,
                     import_batch_id,experiment_batch_id,evidence)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id''',
                    (identifier, code, payload['company_name'], payload['company_key'], principal.userid,
                     payload['source_id'], payload['source_ref'], payload['import_batch_id'],
                     payload['experiment_batch_id'], Jsonb(evidence)))
                prospect_id = cur.fetchone()['id']
                action_name = 'created'
            else:
                existing = self._existing(cur, payload['prospect_code'])
                if not can_see(principal, existing):
                    raise ValueError('未找到可访问的待触达记录')
                prospect_id, code = existing['id'], existing['prospect_code']
                if operation == 'append_contact':
                    action_name = 'contact_appended'
                else:
                    cur.execute('SELECT revision FROM mail_prospects WHERE id=%s FOR UPDATE', (prospect_id,))
                    revision = cur.fetchone()['revision']
                    if payload.get('expected_revision') is None or revision != payload['expected_revision']:
                        raise ValueError('record changed; generate a fresh preview')
                    changes = payload['changes']
                    if set(changes) - UPDATE_FIELDS:
                        raise ValueError('unsupported update field')
                    stored_changes = dict(changes)
                    if 'development_advice' in stored_changes:
                        text = stored_changes.pop('development_advice')
                        if not isinstance(text,str) or not text.strip() or len(text)>4000:
                            raise ValueError('invalid development advice')
                        extended = dict(existing.get('extended_data') or {})
                        extended['manual_development_advice'] = {
                            'text': text, 'actor': principal.userid,
                            'reason': payload['evidence'].get('note') or '',
                            'updated_at': datetime.now(timezone.utc).isoformat()}
                        stored_changes['extended_data'] = Jsonb(extended)
                    if 'company_name' in stored_changes:
                        stored_changes['company_key'] = company_key(stored_changes['company_name'])
                    assignments = ', '.join(f'{key}=%s' for key in stored_changes)
                    cur.execute(f'''UPDATE mail_prospects SET {assignments},revision=revision+1,updated_at=NOW()
                        WHERE id=%s''', (*stored_changes.values(), prospect_id))
                    cur.execute('''INSERT INTO mail_prospect_events(prospect_id,actor_userid,action,detail)
                        VALUES (%s,%s,'updated',%s)''',
                        (prospect_id, principal.userid,
                         Jsonb({'changes': changes, 'before': {k: (current_development_advice(existing) if k == 'development_advice' else existing.get(k)) for k in changes},
                                'reason': payload['evidence'].get('note') or ''})))
                    action_name = 'updated'
            if operation in ('create', 'append_contact') and not reuse_code:
                for item in payload['contacts']:
                    if not item['email']:
                        cur.execute('''INSERT INTO mail_prospect_contacts
                            (prospect_id,contact_name,email,title,role,phone,verified,evidence)
                            VALUES (%s,%s,'',%s,%s,%s,%s,%s)''',
                            (prospect_id, item['contact_name'], item['title'], item['role'],
                             item['phone'], item['verified'], Jsonb(payload['evidence'])))
                        continue
                    cur.execute('''INSERT INTO mail_prospect_contacts
                        (prospect_id,contact_name,email,title,role,phone,verified,evidence)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (prospect_id,email) WHERE email<>'' DO NOTHING''',
                        (prospect_id, item['contact_name'], item['email'], item['title'], item['role'],
                         item['phone'], item['verified'], Jsonb(payload['evidence'])))
                cur.execute('''INSERT INTO mail_prospect_events(prospect_id,actor_userid,action,detail)
                    VALUES (%s,%s,%s,%s)''',
                    (prospect_id, principal.userid, action_name, Jsonb(payload['evidence'])))
            sources = payload.get('sources') or []
            if action_name == 'source_reused':
                # Reuse keeps the original object: no new company, contact or CRM record.
                cur.execute('''INSERT INTO mail_prospect_events(prospect_id,actor_userid,action,detail)
                    VALUES (%s,%s,'source_reused',%s)''',
                    (prospect_id, principal.userid,
                     Jsonb({'reuse_prospect_code': code, 'sources': sources,
                            'created_prospect': False,
                            'note': payload['evidence'].get('note') or ''})))
            sources_saved = self._attach_sources(cur, prospect_id, sources, principal.userid)
            cur.execute('''SELECT prospect_code,company_name,processing_status FROM mail_prospects WHERE id=%s''',
                        (prospect_id,))
            saved = cur.fetchone()
            cur.execute('SELECT COUNT(*) AS n FROM mail_prospect_contacts WHERE prospect_id=%s', (prospect_id,))
            contacts = cur.fetchone()['n']
            result = {'prospect_code': saved['prospect_code'], 'company_name': saved['company_name'],
                      'processing_status': saved['processing_status'], 'contacts': contacts,
                      'source_count': len(sources) if sources_saved else 0}
            if action_name == 'source_reused':
                result['reused'] = True
                result['created_prospect'] = False
            if sources and not sources_saved:
                result['warning'] = ('来源关联表尚未迁移（sql/033_mail_prospect_sources.sql）；'
                                     '本次仅保存旧单来源字段，新增来源标签尚未进入统计。')
            cur.execute('''UPDATE mail_prospect_previews SET state='confirmed',result=%s,updated_at=NOW()
                WHERE token_hash=%s''', (Jsonb(result), digest))
            audit(principal.userid, 'mail:prospect', 'prospect_' + operation, 'ok', code, conn=conn)
        if action_name == 'source_reused':
            return {'type': 'result', 'state': 'prospect_reused', **result,
                    'external_write': '待同步邮件跟进表；未创建客户、线索、联系人或销售活动',
                    'message': (f'已复用原待触达对象 {result["prospect_code"]} 并追加来源标签；'
                                '未新建对象，也未修改已有联系人。负责人未分配时保持为空。')}
        return {'type': 'result', 'state': 'prospect_saved', **result,
                'external_write': '待同步邮件跟进表；未创建客户、线索、联系人或销售活动',
                'message': '待触达记录已保存。负责销售未分配时保持为空，不默认归给操作者。'}

    @staticmethod
    def _attach_sources(cur, prospect_id, sources, actor):
        if not sources:
            return True
        cur.execute("SELECT to_regclass('mail_prospect_sources') AS name")
        if not cur.fetchone()['name']:
            return False
        for item in sources:
            cur.execute('''INSERT INTO mail_prospect_sources
                (prospect_id,source_id,source_name,source_ref,import_batch_id,
                 imported_at,imported_by,evidence)
                VALUES (%s,%s,%s,%s,%s,NOW(),%s,%s)
                ON CONFLICT (prospect_id,source_id,source_ref,import_batch_id) DO NOTHING''',
                (prospect_id, item['source_id'], item['source_name'], item['source_ref'],
                 item['import_batch_id'], actor,
                 Jsonb({'origin': 'prospect_intake', 'source_ref': item['source_ref']})))
        return True

    def cancel(self, principal, token):
        if not TOKEN_RE.fullmatch(str(token or '')):
            raise ValueError('确认令牌格式无效')
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute('''UPDATE mail_prospect_previews SET state='cancelled',updated_at=NOW()
                WHERE token_hash=%s AND actor_userid=%s AND state='pending' RETURNING operation''',
                (digest, principal.userid))
            if not cur.fetchone():
                raise ValueError('预览不存在、已处理或已过期；未写入')
        return {'type': 'result', 'state': 'prospect_cancelled', 'message': '已取消，本次未写入待触达记录。'}

    # ---------- listing ----------
    def list(self, principal, q='', status='', limit=20):
        if status and status not in STATUSES:
            raise ValueError('状态值无效；仅支持：' + '、'.join(STATUSES))
        with self.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT p.*, COALESCE(json_agg(json_build_object(
                    'id',c.id,'contact_name',c.contact_name,'email',c.email,'title',c.title,
                    'role',c.role,'phone',c.phone,'verified',c.verified)
                    ORDER BY c.id) FILTER (WHERE c.id IS NOT NULL),'[]'::json) AS contacts
                FROM mail_prospects p LEFT JOIN mail_prospect_contacts c ON c.prospect_id=p.id
                WHERE (p.created_by=%s OR p.owner_userid=%s OR %s)
                  AND (%s='' OR p.company_name ILIKE %s)
                  AND (%s='' OR p.processing_status=%s)
                GROUP BY p.id ORDER BY p.id DESC LIMIT %s''',
                (principal.userid, principal.userid, bool(principal.all('crm', 'read')),
                 q, '%' + q + '%', status, status, min(50, max(1, int(limit)))))
            rows = [dict(row) for row in cur.fetchall()]
            if rows:
                cur.execute("SELECT to_regclass('mail_prospect_advice') AS name")
                latest = {}
                if cur.fetchone()['name']:
                    cur.execute('''SELECT DISTINCT ON (prospect_id) prospect_id,result_id
                        FROM mail_prospect_advice WHERE prospect_id=ANY(%s)
                        ORDER BY prospect_id,generated_at DESC,id DESC''',
                        ([row['id'] for row in rows],))
                    latest = {item['prospect_id']: item['result_id'] for item in cur.fetchall()}
                for row in rows:
                    row['advice_result_id'] = latest.get(row['id'], '')
        for row in rows:
            row['current_development_advice'] = current_development_advice(row)
            row['score_snapshot'] = row.get('score_snapshot') or {}
            row['projection_state'] = (row.get('projection') or {}).get('state')
            row.pop('projection', None)
        return {'type': 'result', 'state': 'prospect_list', 'items': rows,
                'count': len(rows), 'message': '仅展示本人或负责的待触达记录；未分配负责人不公开给所有邮箱。'}

    # ---------- scoring advice ----------
    def import_advice(self, principal, prospect_code, payload, reason):
        principal.require('crm', 'write')
        if not str(reason or '').strip():
            raise ValueError('导入评分结果必须说明来源与依据，例如来源文件、评测批次和生成时间')
        advice = normalize_advice(payload, prospect_code=prospect_code)
        generated_at = datetime.fromisoformat(advice['generated_at'])
        with self.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            existing = self._existing(cur, prospect_code)
            if not can_see(principal, existing):
                raise ValueError('未找到可访问的待触达记录')
            cur.execute('''SELECT result_id,fingerprint FROM mail_prospect_advice
                WHERE prospect_id=%s AND result_id=%s''', (existing['id'], advice['result_id']))
            row = cur.fetchone()
            plan = plan_advice_import(dict(row) if row else None, advice)
            if plan['state'] == 'duplicate':
                return {'type': 'result', 'state': 'advice_duplicate',
                        'result_id': advice['result_id'], 'rule_version': advice['rule_version'],
                        'message': '同一评分结果已导入，未重复写入，也不会新增工作台记录。'}
            cur.execute('''INSERT INTO mail_prospect_advice
                (prospect_id,result_id,rule_version,grading_rule_version,basis,cooperation_hypothesis,
                 hypothesis_status,verification_questions,suggested_action,progression_conditions,
                 sources,generated_at,imported_by,fingerprint)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (prospect_id,result_id) DO NOTHING RETURNING id''',
                (existing['id'], advice['result_id'], advice['rule_version'],
                 advice['grading_rule_version'], Jsonb(advice['basis']),
                 advice['cooperation_hypothesis']['text'], advice['cooperation_hypothesis']['status'],
                 Jsonb(advice['verification_questions']), Jsonb(advice['suggested_action']),
                 Jsonb(advice['progression_conditions']), Jsonb(advice['sources']),
                 generated_at, principal.userid, advice['fingerprint']))
            saved = cur.fetchone()
            if not saved:
                cur.execute('''SELECT fingerprint FROM mail_prospect_advice
                    WHERE prospect_id=%s AND result_id=%s''', (existing['id'], advice['result_id']))
                clash = cur.fetchone()
                if clash and clash['fingerprint'] == advice['fingerprint']:
                    return {'type': 'result', 'state': 'advice_duplicate',
                            'result_id': advice['result_id'], 'rule_version': advice['rule_version'],
                            'message': '同一评分结果已导入，未重复写入。'}
                raise AdviceError(f'评分结果标识 {advice["result_id"]} 已被不同内容占用；未覆盖，请核对后重试')
            # A new result changes the prospect revision so the next projection updates it once.
            cur.execute('UPDATE mail_prospects SET revision=revision+1,updated_at=NOW() WHERE id=%s',
                        (existing['id'],))
            cur.execute('''INSERT INTO mail_prospect_events(prospect_id,actor_userid,action,detail)
                VALUES (%s,%s,'advice_imported',%s)''',
                (existing['id'], principal.userid, Jsonb({
                    'result_id': advice['result_id'], 'rule_version': advice['rule_version'],
                    'grading_rule_version': advice['grading_rule_version'],
                    'generated_at': advice['generated_at'], 'reason': reason,
                    'advisory_only': True})))
            audit(principal.userid, 'mail:prospect', 'prospect_advice_import', 'ok',
                  prospect_code, conn=conn)
        return {'type': 'result', 'state': 'advice_saved', 'prospect_code': prospect_code,
                'result_id': advice['result_id'], 'rule_version': advice['rule_version'],
                'grading_rule_version': advice['grading_rule_version'],
                'generated_at': advice['generated_at'],
                'message': '评分结果已保存；未生成或发送邮件，未创建客户、联系人、线索、商机或销售活动。'}

    def advice_for(self, principal, prospect_code):
        with self.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            existing = self._existing(cur, prospect_code)
            if not can_see(principal, existing):
                raise ValueError('未找到可访问的待触达记录')
            advice = self._latest_advice(cur, existing['id'])
        if not advice:
            return {'type': 'result', 'state': 'advice_missing', 'prospect_code': prospect_code,
                    'message': '该待触达对象尚未导入评分开发建议；原 21 列录入与同步不受影响。'}
        return {'type': 'result', 'state': 'prospect_advice', 'prospect_code': prospect_code,
                'company_name': existing.get('company_name') or '', 'advice': advice,
                'development_advice': render_development_advice(advice),
                'score_result_version': advice['result_id'],
                'advisory_only': True, 'not_customer_confirmed': True,
                'message': '开发建议仅供内部参考，不表示客户已确认需求；基于建议起草邮件需另行授权，'
                           '本动作不生成、不保存草稿，也不发送邮件。'}

    # ---------- linking ----------
    def link_sent_mail(self, actor, mailbox, limit=200, *, screened_only=False):
        principal = self.principal_loader(actor)
        counts = {'linked': 0, 'needs_review': 0, 'replies_linked': 0}
        with self.connect() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute('''SELECT * FROM customer_email_interactions cei
                    WHERE cei.actor_userid=%s AND cei.mailbox=%s AND cei.direction='outbound'
                      AND cei.event_kind='sent' AND NOT EXISTS
                      (SELECT 1 FROM mail_prospect_links l WHERE l.interaction_id=cei.id)
                    ORDER BY cei.id LIMIT %s''', (actor, mailbox, max(1, min(500, limit))))
                sends = cur.fetchall()
                for row in sends:
                    if screened_only:
                        from app.mail.business_screening import projection_gate
                        if not projection_gate(cur, row, actor, mailbox):
                            continue
                    addresses, _ = outbound_recipients(dict(row))
                    if not addresses:
                        continue
                    cur.execute('''SELECT DISTINCT p.id,p.prospect_code FROM mail_prospects p
                        JOIN mail_prospect_contacts c ON c.prospect_id=p.id
                        WHERE c.email=ANY(%s) AND (p.created_by=%s OR p.owner_userid=%s OR %s)''',
                        (addresses, actor, actor, bool(principal.all('crm', 'read'))))
                    matches = cur.fetchall()
                    if len(matches) == 1:
                        self._link_row(cur, row['id'], matches[0]['id'], actor,
                                       {'via': 'recipient_email', 'addresses': addresses})
                        self._on_send(cur, matches[0]['id'])
                        counts['linked'] += 1
                    elif len(matches) > 1:
                        cur.execute('''INSERT INTO mail_prospect_links
                            (interaction_id,state,candidate_ids,evidence)
                            VALUES (%s,'needs_review',%s,%s) ON CONFLICT (interaction_id) DO NOTHING''',
                            (row['id'], [item['id'] for item in matches],
                             Jsonb({'via': 'recipient_email', 'addresses': addresses,
                                    'reason': '同一邮箱对应多个待触达公司，需人工确认'})))
                        counts['needs_review'] += 1
                cur.execute('''SELECT cei.* FROM customer_email_interactions cei
                    WHERE cei.actor_userid=%s AND cei.mailbox=%s AND cei.direction='inbound'
                      AND jsonb_array_length(COALESCE(cei.refs,'[]'::jsonb))>0
                      AND NOT EXISTS (SELECT 1 FROM mail_prospect_links l WHERE l.interaction_id=cei.id)
                    ORDER BY cei.id LIMIT %s''', (actor, mailbox, max(1, min(500, limit))))
                for row in cur.fetchall():
                    if screened_only:
                        from app.mail.business_screening import projection_gate
                        if not projection_gate(cur, row, actor, mailbox):
                            continue
                    cur.execute('''SELECT DISTINCT l.prospect_id FROM mail_prospect_links l
                        JOIN customer_email_interactions s ON s.id=l.interaction_id
                        WHERE l.state='linked' AND s.actor_userid=%s AND s.mailbox=%s
                          AND s.direction='outbound'
                          AND s.message_id IN (SELECT jsonb_array_elements_text(%s))''',
                        (actor, mailbox, Jsonb(row['refs'] or [])))
                    targets = cur.fetchall()
                    if len(targets) != 1:
                        continue
                    self._link_row(cur, row['id'], targets[0]['prospect_id'], actor,
                                   {'via': 'thread_reference', 'refs': row['refs']})
                    human = row['event_kind'] in ('reply_unreviewed', 'human_reply')
                    self._on_reply(cur, targets[0]['prospect_id'], row['sender_email'],
                                   row['received_at'], human)
                    counts['replies_linked'] += 1
        return counts

    @staticmethod
    def _link_row(cur, interaction_id, prospect_id, actor, evidence, force=False):
        evidence = dict(evidence or {})
        # Freeze the advice version at send/link time. Re-linking must not replace
        # an already captured version, so a sent row never follows later scoring.
        cur.execute('''SELECT c.direction,l.evidence FROM customer_email_interactions c
            LEFT JOIN mail_prospect_links l ON l.interaction_id=c.id WHERE c.id=%s''',
            (interaction_id,))
        previous = cur.fetchone()
        previous = dict(previous) if previous else {}
        evidence = merge_advice_evidence(previous.get('evidence'), evidence)
        if previous.get('direction') == 'outbound' and not evidence.get('advice_result_id'):
            advice = ProspectService._latest_advice(cur, prospect_id)
            if advice:
                evidence['advice_result_id'] = advice['result_id']
                evidence['advice_version'] = advice['rule_version']
                try:
                    evidence['advice_text'] = render_development_advice(advice)
                except AdviceError as error:
                    # Keep the version identifiers; the projection will report the
                    # rendering problem instead of writing a partial suggestion.
                    evidence['advice_render_error'] = str(error)
        cur.execute('''INSERT INTO mail_prospect_links
            (interaction_id,prospect_id,state,evidence,linked_by)
            VALUES (%s,%s,'linked',%s,%s)
            ON CONFLICT (interaction_id) DO UPDATE SET
                prospect_id=EXCLUDED.prospect_id,state='linked',evidence=EXCLUDED.evidence,
                linked_by=EXCLUDED.linked_by,updated_at=NOW()
            WHERE mail_prospect_links.state='needs_review' OR %s''',
            (interaction_id, prospect_id, Jsonb(evidence), actor, bool(force)))
        cur.execute('''UPDATE customer_email_interactions
            SET raw_data=jsonb_set(COALESCE(raw_data,'{}'::jsonb),
                '{mail_crm_projection,state}','"stale"'::jsonb)
            WHERE id=%s AND raw_data->'mail_crm_projection'->>'state'='synced' ''',
            (interaction_id,))

    @staticmethod
    def _on_send(cur, prospect_id):
        cur.execute('''UPDATE mail_prospects SET
            processing_status=CASE
                WHEN processing_status='待触达' THEN '待回复'
                WHEN processing_status='待回复' AND
                    (SELECT COUNT(*) FROM mail_prospect_links l
                     JOIN customer_email_interactions s ON s.id=l.interaction_id
                     WHERE l.prospect_id=mail_prospects.id AND l.state='linked'
                       AND s.direction='outbound' AND s.event_kind='sent')>1 THEN '跟进中'
                ELSE processing_status END,
            revision=revision+1,updated_at=NOW()
            WHERE id=%s AND processing_status IN ('待触达','待回复')''', (prospect_id,))

    @staticmethod
    def _on_reply(cur, prospect_id, sender, received_at, human):
        if not human or received_at is None:
            return
        cur.execute('''UPDATE mail_prospects SET
            last_reply_at=GREATEST(COALESCE(last_reply_at,%s),%s),
            last_reply_sender=CASE WHEN last_reply_at IS NULL OR %s>=last_reply_at
                THEN %s ELSE last_reply_sender END,
            processing_status=CASE WHEN processing_status IN ('待回复','跟进中')
                THEN '待处理回复' ELSE processing_status END,
            revision=revision+1,updated_at=NOW()
            WHERE id=%s AND processing_status<>'已结束' ''',
            (received_at, received_at, received_at, sender, prospect_id))

    def resolve_link(self, principal, mail_id, prospect_code, reason):
        if not reason.strip():
            raise ValueError('修正关联必须说明依据，便于审计')
        with self.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT * FROM customer_email_interactions
                WHERE id=%s AND actor_userid=%s''', (mail_id, principal.userid))
            mail = cur.fetchone()
            if not mail:
                raise ValueError('未找到本人可访问的邮件')
            if not (principal.all('mail:' + mail['mailbox'], 'write')
                    or principal.userid == mail['actor_userid']):
                raise ValueError('无权修正该邮件的关联')
            existing = self._existing(cur, prospect_code)
            if not can_see(principal, existing):
                raise ValueError('未找到可访问的待触达记录')
            if mail['direction'] == 'outbound' and mail['event_kind'] != 'sent':
                raise ValueError('仅实际发出的邮件可以关联待触达对象')
            self._link_row(cur, mail_id, existing['id'], principal.userid,
                           {'via': 'manual_review', 'reason': reason}, force=True)
            if mail['direction'] == 'outbound':
                self._on_send(cur, existing['id'])
            else:
                human = mail['event_kind'] in ('reply_unreviewed', 'human_reply')
                self._on_reply(cur, existing['id'], mail['sender_email'], mail['received_at'], human)
            cur.execute('''INSERT INTO mail_prospect_events(prospect_id,actor_userid,action,detail)
                VALUES (%s,%s,'mail_linked',%s)''',
                (existing['id'], principal.userid,
                 Jsonb({'mail_id': mail_id, 'reason': reason})))
            audit(principal.userid, 'mail:prospect', 'prospect_link_resolved', 'ok',
                  prospect_code, conn=conn)
        return {'type': 'result', 'state': 'link_resolved', 'prospect_code': prospect_code,
                'mail_id': mail_id, 'message': '关联已修正并记录依据；未修改客户、线索或负责人。'}

    # ---------- company-level source report ----------
    def source_report(self, principal, action):
        from app.mail.accounts import authorize_mail
        from app.mail.source_report import DATE_TYPES, METRICS, beijing_window
        from app.mail.source_report import source_report as build_report
        from app.mail.sources import source_aliases
        mailbox = authorize_mail(principal.userid, 'read', principal)
        date_type = action.date_type or 'first_touch'
        if date_type not in DATE_TYPES:
            raise ValueError('日期口径必须是 first_touch、reply 或 imported')
        unknown_metrics = set(action.metrics) - set(METRICS)
        if unknown_metrics:
            raise ValueError('未知指标：' + '、'.join(sorted(unknown_metrics)) +
                             '；可选 objects、contacts、sent、replies、reply_rate、failures、all')
        aliases = source_aliases()
        filter_ids = set()
        for name in action.source_names:
            name = str(name or '').strip()
            if not name:
                continue
            if len(name) > 100:
                raise ValueError('来源名称过长；请使用来源名或稳定ID')
            if name in ('来源未知', '未知', 'unknown'):
                filter_ids.add('')
            else:
                filter_ids.add(canonical_source(name, name, aliases)['source_id'])
        start, end, range_meta = beijing_window(action.start_date, action.end_date)
        as_of = datetime.now(timezone.utc)
        with self.connect() as conn:
            conn.execute('SET TRANSACTION READ ONLY')
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute('''SELECT id,prospect_code,company_name,created_by,owner_userid,
                        source_id,source_ref,import_batch_id,created_at
                    FROM mail_prospects
                    WHERE (created_by=%s OR owner_userid=%s OR %s)
                    ORDER BY id LIMIT 10001''',
                    (principal.userid, principal.userid, bool(principal.all('crm', 'read'))))
                prospects = [dict(row) for row in cur.fetchall()]
                if len(prospects) > 10000:
                    raise ValueError('可见待触达对象过多，请缩小来源或日期范围；不使用不完整名单统计')
                ids = [row['id'] for row in prospects]
                source_rows = []
                if ids:
                    cur.execute("SELECT to_regclass('mail_prospect_sources') AS name")
                    if cur.fetchone()['name']:
                        cur.execute('''SELECT prospect_id,source_id,source_name,source_ref,
                                import_batch_id,imported_at
                            FROM mail_prospect_sources WHERE prospect_id=ANY(%s)
                            ORDER BY imported_at,id''', (ids,))
                        source_rows = [dict(row) for row in cur.fetchall()]
                verified = {}
                if ids:
                    cur.execute('''SELECT prospect_id,BOOL_OR(verified) AS verified
                        FROM mail_prospect_contacts WHERE prospect_id=ANY(%s)
                        GROUP BY prospect_id''', (ids,))
                    verified = {row['prospect_id']: bool(row['verified']) for row in cur.fetchall()}
                rows = []
                if ids:
                    cur.execute('''SELECT cei.*,l.prospect_id FROM customer_email_interactions cei
                        JOIN mail_prospect_links l
                          ON l.interaction_id=cei.id AND l.state='linked'
                        WHERE cei.actor_userid=%s AND cei.mailbox=%s
                          AND l.prospect_id=ANY(%s)
                        ORDER BY cei.id LIMIT 20001''', (principal.userid, mailbox, ids))
                    rows = [dict(row) for row in cur.fetchall()]
                    if len(rows) > 20000:
                        raise ValueError('关联邮件过多，请缩小日期或来源范围；不使用不完整数据算指标')
        grouped = {}
        for row in source_rows:
            grouped.setdefault(row['prospect_id'], []).append(row)
        for prospect in prospects:
            pid = prospect['id']
            stored = grouped.get(pid, [])
            legacy = []
            if prospect.get('source_id'):
                legacy.append({'source_id': prospect['source_id'],
                               'source_name': prospect['source_id'],
                               'source_ref': prospect.get('source_ref') or '',
                               'imported_at': prospect.get('created_at')})
            prospect['sources'] = canonical_sources(stored + legacy, aliases)
            prospect['imported_at'] = min(
                [item['imported_at'] for item in prospect['sources'] if item.get('imported_at')]
                or [prospect.get('created_at')])
            refs = [item.get('source_ref') for item in stored] + [prospect.get('source_ref')]
            # Traceability only: a verified contact or source record ID never proves the
            # subject is the same company, so nothing here may be called "confirmed".
            prospect['traceability_gap'] = (not verified.get(pid, False)) or not any(refs)
        report = build_report(rows, prospects, date_type=date_type, start=start, end=end,
                              as_of=as_of, observation_days=action.observation_days,
                              source_filter=filter_ids or None, requested_metrics=action.metrics)
        report['date_range'].update(range_meta)
        return {'type': 'result', 'state': 'source_report', 'mailbox': mailbox,
                'permission_scope': ('管理员：全部可见待触达对象' if principal.all('crm', 'read')
                                     else '仅本人创建或负责的待触达对象') + '；邮件指标仅统计本人邮箱',
                'query': {'sources': sorted(filter_ids), 'date_type': date_type,
                          'observation_days': action.observation_days,
                          'start_date': action.start_date, 'end_date': action.end_date,
                          'metrics': action.metrics},
                'report': report,
                'message': report['note']}

    # ---------- authoritative experiment report ----------
    def experiment_report(self, principal, mailbox, days=90, observation_days=14):
        principal.require('mail:' + mailbox, 'read', principal.userid)
        now = datetime.now(timezone.utc)
        start = now - timedelta(days=days)
        with self.connect() as conn:
            conn.execute('SET TRANSACTION READ ONLY')
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute('''SELECT cei.*, l.prospect_id FROM customer_email_interactions cei
                    LEFT JOIN mail_prospect_links l
                      ON l.interaction_id=cei.id AND l.state='linked'
                    WHERE cei.actor_userid=%s AND cei.mailbox=%s
                      AND COALESCE(cei.sent_at,cei.received_at,cei.created_at)>=%s
                    ORDER BY cei.id LIMIT 20001''', (principal.userid, mailbox, start))
                rows = [dict(row) for row in cur.fetchall()]
                if len(rows) > 20000:
                    raise ValueError('记录过多，请缩小统计窗口；不使用不完整数据算指标')
                ids = sorted({row['prospect_id'] for row in rows if row.get('prospect_id')})
                assignments = {}
                if ids:
                    cur.execute('''SELECT id,prospect_code,source_id,experiment_batch_id,score_snapshot
                        FROM mail_prospects WHERE id=ANY(%s)''', (ids,))
                    prospects = {row['id']: dict(row) for row in cur.fetchall()}
                    for row in rows:
                        prospect = prospects.get(row.get('prospect_id'))
                        if not prospect or not prospect['source_id'] or not prospect['experiment_batch_id']:
                            continue
                        assignments[row['id']] = {
                            'source_id': prospect['source_id'],
                            'batch_id': prospect['experiment_batch_id'],
                            'prospect_code': prospect['prospect_code'],
                            'score_version': (prospect.get('score_snapshot') or {}).get('version'),
                        }
        from app.mail.experiments import experiment_report
        report = experiment_report(rows, assignments, actor=principal.userid, mailbox=mailbox,
                                   start=start, end=now, as_of=now,
                                   observation_days=observation_days)
        report['authoritative_assignments'] = 'mail_prospects'
        report['stats_limits'] = ('仅统计本人邮箱内、已确认待触达对象且配置来源与实验批次的邮件；'
                                  '历史缺少To/Cc证据时按旧合集统计并标注未验证；不宣称ROI')
        return report

    # ---------- projection to the single WeCom workbench ----------
    def sync_projection(self, actor, limit=50):
        # The workbench switch alone may drive prospect projection; mail sync keeps its own gate.
        if (os.getenv('UTIDE_MAIL_CRM_SYNC_ENABLED') != '1'
                and os.getenv('UTIDE_MAIL_WORKBENCH_SYNC_ENABLED') != '1'):
            return {'state': 'disabled', 'synced': 0}
        principal = self.principal_loader(actor)
        principal.require('mail:crm-sync', 'write', actor)
        from app.mail.accounts import authorize_mail
        authorize_mail(actor, 'read', principal)
        from app.mail.crm_projection import ProjectionRepository, WeComMailSink
        from app.mappings.mail_workbench import encode_mail_workbench
        from app.wecom_client import _plain_text_cell_value
        sink = WeComMailSink()
        if getattr(sink, 'layout', 'legacy') != 'workbench21':
            return {'state': 'layout_mismatch', 'synced': 0}
        repo = ProjectionRepository()
        try:
            labels = json.loads(os.getenv('UTIDE_MAIL_CRM_OWNER_LABELS_JSON') or '{}')
            if not isinstance(labels, dict):
                labels = {}
        except ValueError:
            labels = {}
        counts = {'synced': 0, 'needs_review': 0, 'outcome_unknown': 0}
        with self.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT * FROM mail_prospects p
                WHERE (p.created_by=%s OR p.owner_userid=%s OR %s)
                  AND (
                    COALESCE(p.projection->>'state','pending') IN
                        ('pending','failed','creating','outcome_unknown','stale')
                    OR (p.projection->>'state'='needs_review' AND p.projection->>'retry'='true')
                    OR (p.projection->>'state'='synced'
                        AND COALESCE((p.projection->>'revision')::bigint,0)<>p.revision)
                  )
                ORDER BY p.id LIMIT %s''',
                (actor, actor, bool(principal.all('crm', 'read')), max(1, min(100, limit))))
            prospects = [dict(row) for row in cur.fetchall()]
        for prospect in prospects:
            with self.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
                cur.execute('SELECT * FROM mail_prospect_contacts WHERE prospect_id=%s ORDER BY id',
                            (prospect['id'],))
                contacts = [dict(row) for row in cur.fetchall()]
                advice = self._latest_advice(cur, prospect['id'])
            code = prospect['prospect_code']
            state = (prospect.get('projection') or {}).get('state', 'pending')
            extra = getattr(sink, 'extra_fields', {})
            if advice and not extra:
                # Keep the original 21 columns usable and report the missing columns.
                counts['advice_not_synced'] = counts.get('advice_not_synced', 0) + 1
                advice = None
            try:
                raw_cells = prospect_workbench_cells(
                    prospect, contacts, labels, advice=advice,
                    advice_limit=getattr(sink, 'advice_limit', None),
                    version_limit=getattr(sink, 'version_limit', None))
                cells = encode_mail_workbench(raw_cells, sink.options, extra)
            except (ValueError, AdviceError) as error:
                self._save_projection(code, 'needs_review', retry=False, reason=str(error))
                counts['needs_review'] += 1
                continue
            wanted = {}
            with repo.guard(code):
                matches = sink.lookup(code)
                if len(matches) > 1:
                    self._save_projection(code, 'needs_review', retry=False)
                    counts['needs_review'] += 1
                    continue
                if not matches and state in ('creating', 'outcome_unknown'):
                    self._save_projection(code, 'needs_review', retry=False)
                    counts['needs_review'] += 1
                    continue
                if matches and extra:
                    remote_values = matches[0].get('values') or {}
                    remote = {name: _plain_text_cell_value(remote_values.get(field_id))
                              for name, field_id in extra.items() if name in raw_cells}
                    wanted = {name: _plain_text_cell_value(raw_cells[name]) for name in remote}
                    conflicts = advice_remote_conflicts(
                        (prospect.get('projection') or {}).get('advice'), remote, wanted)
                    if conflicts:
                        names = '、'.join(ADVICE_TITLES[name] for name in conflicts)
                        self._save_projection(
                            code, 'needs_review', retry=False,
                            reason=f'{names}已被人工修改，未覆盖；请核对表格内容后重排投影')
                        counts['needs_review'] += 1
                        continue
                self._save_projection(code, 'creating')
                try:
                    record = sink.write(matches[0]['record_id'] if matches else None, cells)
                    verified = sink.lookup(code)
                    if len(verified) != 1 or verified[0]['record_id'] != record or any(
                            _plain_text_cell_value((verified[0].get('values') or {}).get(key))
                            != _plain_text_cell_value(wanted) for key, wanted in cells.items()):
                        raise ValueError('mail_workbench_readback_failed')
                    snapshot = {name: wanted[name] for name in ADVICE_TITLES if name in wanted}
                    if snapshot:
                        self._save_projection(code, 'synced', record_id=record,
                                              revision=prospect['revision'], advice=snapshot)
                    else:
                        self._save_projection(code, 'synced', record_id=record,
                                              revision=prospect['revision'])
                    counts['synced'] += 1
                except Exception:
                    self._save_projection(code, 'outcome_unknown')
                    counts['outcome_unknown'] += 1
        return {'state': 'completed', 'counts': counts}

    def _save_projection(self, code, state, **extra):
        with self.connect() as conn:
            conn.execute('''UPDATE mail_prospects
                SET projection=jsonb_set(COALESCE(projection,'{}'::jsonb),'{state}',to_jsonb(%s::text))
                    || %s, updated_at=NOW()
                WHERE prospect_code=%s''',
                (state, Jsonb({'retry': False, 'at': datetime.now(timezone.utc).isoformat(), **extra}), code))

    def retry_projection(self, codes):
        with self.connect() as conn:
            changed = conn.execute('''UPDATE mail_prospects
                SET projection=jsonb_set(COALESCE(projection,'{}'::jsonb),'{retry}','true'::jsonb),
                    revision=revision+1, updated_at=NOW()
                WHERE prospect_code=ANY(%s) RETURNING prospect_code''', (list(codes),)).fetchall()
        return [row[0] for row in changed]


def handle_prospect_action(principal, data):
    action = ProspectAction.model_validate(data)
    from app.screening.intake_service import ScreeningIntakeService
    intake = ScreeningIntakeService()
    if action.target_kind == 'ai_lead':
        if action.action == 'list' and not set(data)-{'action','target_kind','q','limit'}:
            from app.screening.followup import search
            return search(principal, action.q, action.limit)
        if action.action == 'preview' and action.operation == 'update' and not set(data)-{
                'action','target_kind','operation','prospect_code','fields','contacts'}:
            from app.screening.followup import preview
            return preview(principal, action.prospect_code, {**action.fields,
                           **({'contacts': data['contacts']} if 'contacts' in data else {})})
        if action.action not in ('preview','import_preview') or set(data)-{'action','target_kind','records','file_id','mapping_hints','same_name_policy','source_name','contact_kinds'}:
            raise ValueError('AI线索录入请提供结构化records并先预览；确认由原批次通道处理')
        return intake.preview_file(principal, action) if action.file_id else intake.preview(principal, action.records)
    if action.action == 'confirm' and action.confirmation_token and intake.owns_confirmation(principal.userid, action.confirmation_token):
        if set(data)-{'action','confirmation_token'}: raise ValueError('确认必须单独提交原凭证')
        return intake.confirm(principal, action.confirmation_token)
    if action.action == 'import_cancel' and action.import_batch_id and intake.owns_confirmation(principal.userid,batch=action.import_batch_id):
        if set(data)-{'action','import_batch_id'}: raise ValueError('取消必须单独提交原批次')
        return intake.cancel(principal, action.import_batch_id)
    if action.action == 'confirm':
        if not action.confirmation_token:
            raise ValueError('确认必须单独提交原预览令牌')
        if set(data) - {'action', 'confirmation_token'}:
            raise ValueError('确认必须单独提交，不能附新资料')
        if action.confirmation_token.startswith('ri.'):
            from app.mail.roster_import import RosterImportService
            return RosterImportService().confirm(principal, action.confirmation_token)
        return ProspectService().confirm(principal, action.confirmation_token)
    if action.confirmation_token and action.action not in ('cancel', 'import_cancel'):
        raise ValueError('确认必须单独提交，不能与录入或查询混用')
    service = ProspectService()
    if action.action == 'preview':
        return service.preview(principal, action)
    if action.action == 'import_preview':
        from app.mail.roster_import import RosterImportService
        return RosterImportService().preview(principal, action)
    if action.action == 'import_cancel':
        if set(data) - {'action', 'confirmation_token', 'import_batch_id'}:
            raise ValueError('取消名单须单独提供 confirmation_token 或 import_batch_id')
        from app.mail.roster_import import RosterImportService
        return RosterImportService().cancel(principal, action.confirmation_token,
                                             batch_code=action.import_batch_id)
    if action.action == 'cancel':
        if not action.confirmation_token:
            raise ValueError('取消需要提供原预览令牌')
        if set(data) - {'action', 'confirmation_token'}:
            raise ValueError('取消必须单独提交原预览令牌')
        return service.cancel(principal, action.confirmation_token)
    if action.action == 'list':
        return service.list(principal, action.q, action.status, action.limit)
    if action.action == 'link_resolve':
        if not action.mail_id or not action.prospect_code:
            raise ValueError('修正关联需提供邮件编号与待触达编号')
        return service.resolve_link(principal, action.mail_id, action.prospect_code, action.reason)
    if action.action == 'source_report':
        return service.source_report(principal, action)
    if action.action == 'experiment_report':
        from app.mail.accounts import authorize_mail
        mailbox = authorize_mail(principal.userid, 'read', principal)
        return {'type': 'result', 'state': 'experiment_report',
                'data': service.experiment_report(principal, mailbox, action.days,
                                                  action.observation_days)}
    if action.action == 'advice_import':
        if not action.prospect_code:
            raise ValueError('导入评分结果需要提供待触达编号 MP-...')
        if action.advice is None:
            raise ValueError('导入评分结果需要提供评分模块真实输出的五段建议结构，不能只给评分或等级')
        return service.import_advice(principal, action.prospect_code, action.advice, action.reason)
    if action.action == 'advice_get':
        if not action.prospect_code:
            raise ValueError('查询开发建议需要提供待触达编号 MP-...')
        return service.advice_for(principal, action.prospect_code)
    raise ValueError('未知的待触达动作')


def admin_assign(actor, prospect_code, *, owner_userid=None, score_snapshot=None, reason=''):
    """Trusted administrator maintenance: owner and score snapshot only.

    The agent and the model cannot call this; it exists for the local admin CLI.
    """
    principal = load_principal(actor)
    principal.require('crm', 'write')
    if not reason.strip():
        raise ValueError('管理员修改负责人或评分必须说明依据')
    updates, detail = [], {'reason': reason}
    if owner_userid:
        updates.append(('owner_userid', owner_userid))
        detail['owner_userid'] = owner_userid
    if score_snapshot is not None:
        if not isinstance(score_snapshot, dict) or set(score_snapshot) - {
                'score', 'version', 'scored_at', 'dimensions', 'model', 'tier'}:
            raise ValueError('评分快照仅接受 score/version/scored_at/dimensions/model/tier')
        updates.append(('score_snapshot', Jsonb(score_snapshot)))
        detail['score_snapshot'] = score_snapshot
    if not updates:
        raise ValueError('没有需要修改的负责人或评分')
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SELECT * FROM mail_prospects WHERE prospect_code=%s', (prospect_code,))
        before = cur.fetchone()
        if not before:
            raise ValueError('未找到待触达记录')
        if owner_userid:
            cur.execute('SELECT 1 FROM agent_users WHERE wecom_userid=%s AND is_active', (owner_userid,))
            if not cur.fetchone():
                raise ValueError('负责销售必须是已启用的可信企微用户；未修改')
        columns = ', '.join(f'{name}=%s' for name, _ in updates)
        cur.execute(f'''UPDATE mail_prospects SET {columns},revision=revision+1,updated_at=NOW()
            WHERE prospect_code=%s''', (*[value for _, value in updates], prospect_code))
        cur.execute('''INSERT INTO mail_prospect_events(prospect_id,actor_userid,action,detail)
            VALUES (%s,%s,'admin_assign',%s)''', (before['id'], actor, Jsonb(detail)))
        audit(actor, 'mail:prospect', 'prospect_admin_assign', 'ok', prospect_code, conn=conn)
    return {'state': 'updated', 'prospect_code': prospect_code, 'detail': detail}
