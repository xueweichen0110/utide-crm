"""Generic roster import into the mail module (preview -> confirm).

Reuses the authorised attachment (`file_id`) and its cached document parse; the
bounded cell reader only fills what the cached blocks lack (sheet names, exact
cell positions, formulas, hyperlinks). No new upload, no second document service
call, no CRM writes, no mail generation or sending.

Transaction policy: one transaction per confirmation, one SAVEPOINT per row.
A data error isolates that row; a process interruption rolls back the whole
uncommitted transaction and the batch stays ``preview`` so it can be retried.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.access_control import audit, load_principal
from app.db import get_connection
from app.document_files import FileService
from app.mail.prospects import PREVIEW_TTL, ProspectService, can_see, company_key
from app.mail.roster_xlsx import analyze
from app.mail.sources import canonical_source

TOKEN_RE = re.compile(r'^ri\.[0-9a-f]{32}$')
BINDING_KEYS = ('file_sha256', 'mapping_hash', 'options_hash', 'plan_hash',
                'row_count', 'file_id')
MAX_PLAN_BYTES = 24 * 1024 * 1024


class ImportRowError(ValueError):
    """A single row cannot be written; other rows keep their outcome."""


def hash_json(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     default=str).encode()).hexdigest()


def binding_mismatches(scope, batch):
    """Fields the confirmation token and stored batch must agree on."""
    return [key for key in BINDING_KEYS
            if str((scope or {}).get(key) or '') != str((batch or {}).get(key) or '')]


def merge_score_snapshot(existing, incoming):
    """Never overwrite an existing value silently."""
    merged = dict(existing or {})
    conflicts = {}
    for key, value in (incoming or {}).items():
        if merged.get(key) not in (None, '', value):
            conflicts[key] = {'existing': merged[key], 'incoming': value}
        elif merged.get(key) in (None, ''):
            merged[key] = value
    return merged, conflicts


def plan_hashes(filename, file_sha256, structure, options, rows, details, summary):
    """Hashes that a confirmation token and a stored batch must agree on.

    ``plan_hash`` deliberately embeds both the mapping and the options hashes:
    a parse or hint change that leaves the rows identical must still produce a
    different plan, otherwise an old batch would be reused while the new token
    carries a different mapping (the MI-20261117-000003 failure).
    """
    mapping_hash = hash_json({'filename': filename, 'file_sha256': file_sha256,
                              'structure': structure,
                              'hints': (options or {}).get('mapping_hints') or {}})
    options_hash = hash_json({key: (options or {}).get(key) or ''
                              for key in ('source_name', 'same_name_policy', 'existing_policy')})
    plan_hash = hash_json({'file_sha256': file_sha256, 'filename': filename,
                           'mapping_hash': mapping_hash, 'options_hash': options_hash,
                           'row_count': len(rows), 'rows': rows, 'details': details,
                           'summary': summary})
    return mapping_hash, options_hash, plan_hash


class RosterImportService:
    def __init__(self, connect=get_connection, principal_loader=load_principal,
                 files=None, analyzer=None):
        self.connect = connect
        self.principal_loader = principal_loader
        self.files = files or FileService()
        self.analyzer = analyzer or analyze

    # ---------- preview ----------
    def preview(self, principal, action):
        file_id = str(getattr(action, 'file_id', '') or '').strip()
        if not file_id:
            raise ValueError('请提供本人已上传的 xlsx 名单 file_id；可先用 utide_read_file 核对文件。'
                             '本次未重新上传、未解析新副本')
        try:
            uuid.UUID(file_id)
        except ValueError:
            raise ValueError('file_id 格式无效；请使用上传后返回的文件编号') from None
        try:
            meta, content = self.files.read_source(principal.userid, file_id)
        except HTTPException as error:
            if error.status_code == 404:
                raise ValueError('未找到该文件或文件不属于本人；请用本人 file_id，不要重复上传') from None
            if error.status_code == 410:
                raise ValueError('该文件已超过保留期限；请重新上传后使用新的 file_id') from None
            raise
        if meta.get('file_type') != 'xlsx':
            raise ValueError(f'名单导入只支持 XLSX；当前文件《{meta.get("filename", "未命名")}》'
                             f'为 {meta.get("file_type", "未知类型")}')
        cached = self.files.cached_result(principal.userid, file_id)
        return self.preview_content(
            principal, meta.get('filename') or '名单.xlsx', content,
            source_name=getattr(action, 'source_name', '') or '',
            mapping_hints=getattr(action, 'mapping_hints', None) or {},
            same_name_policy=getattr(action, 'same_name_policy', '') or '',
            existing_policy=getattr(action, 'existing_policy', '') or '',
            file_id=file_id, cached=cached, file_size=meta.get('size') or len(content))

    def preview_content(self, principal, filename, content, *, source_name='', mapping_hints=None,
                        same_name_policy='', existing_policy='', file_id='', cached=None,
                        file_size=None):
        if same_name_policy not in ('', 'merge', 'hold'):
            raise ValueError('同一文件内同名处理只支持 merge 或 hold；本次未生成预览')
        if existing_policy not in ('', 'reuse', 'hold'):
            raise ValueError('已存在同名对象时只支持 reuse 或 hold；本次未生成预览')
        options = {'source_name': source_name, 'mapping_hints': mapping_hints or {},
                   'same_name_policy': same_name_policy}
        analysis = self.analyzer(content, filename, options)
        document_parse = self._document_parse_summary(cached)
        base = {'type': 'result', 'file_id': file_id, 'filename': analysis['filename'],
                'file_sha256': analysis['file_sha256'], 'document_parse': document_parse}
        if analysis['mapping_needed']:
            return {**base, 'state': 'mapping_needed',
                    'sheets': analysis['structure'], 'mapping_needed': analysis['mapping_needed'],
                    'message': ('以下工作表未能可靠识别为业务表或缺少公司名称列；'
                                '请提供 mapping_hints（工作表→{role,header_row,columns}）后重新预览。'
                                '本次未生成确认令牌，也未写入任何记录。')}
        if analysis['conflicts'] and not same_name_policy:
            return {**base, 'state': 'same_name_conflict', 'conflicts': analysis['conflicts'],
                    'message': ('同一文件内存在归一化名称相同的行；名称相同仍可能是不同主体。'
                                '请选择 same_name_policy=merge（确认合并）或 hold（保留待核对），'
                                '本次未生成确认令牌。')}
        with self.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT to_regclass('mail_prospect_sources') AS name")
            if not cur.fetchone()['name']:
                raise ValueError('来源关联表尚未迁移（sql/033_mail_prospect_sources.sql）；'
                                 '本次未生成预览，请管理员执行 031→032→033→034 后重试')
            existing = self._existing_index(cur, principal, analysis['rows'])
            hidden = [row for row in analysis['rows'] if row.get('existing_hidden')]
            if hidden and existing_policy != 'hold':
                return {**base, 'state': 'existing_hidden', 'rows': hidden[:50],
                        'message': ('以下公司名称已存在但本人无权访问；为避免误建重复主体，本次未生成令牌。'
                                    '请管理员核对该对象的主体与负责人，或改用 existing_policy=hold 跳过这些行。')}
            reuse_candidates = [row for row in analysis['rows']
                                if row.get('existing_prospect_code')]
            if reuse_candidates and not existing_policy:
                return {**base, 'state': 'existing_candidates',
                        'candidates': [{key: row.get(key) for key in
                                        ('sheet', 'row', 'company_name', 'external_code',
                                         'existing_prospect_code', 'existing_sources',
                                         'existing_source_count')} for row in reuse_candidates[:200]],
                        'message': ('以下公司按归一化名称与本模块已有对象相同。名称只是候选，'
                                    '不能单独证明同一主体；请核对已有来源与对象编号后选择 '
                                    'existing_policy=reuse（复用并追加来源）或 hold（跳过这些行）。'
                                    '本次未生成确认令牌。')}
            for row in analysis['rows']:
                if row.get('existing_prospect_code') and existing_policy == 'reuse':
                    row['disposition'] = 'reuse'
                    row['reuse_basis'] = 'normalized_name'
                elif row.get('existing_prospect_code') and existing_policy == 'hold':
                    row['state'] = 'failed'
                    row['error'] = ('同名待触达对象已存在；按设置保留核对，未导入。'
                                    f'原对象：{row.get("existing_prospect_code")}')
                    row['disposition'] = 'skip'
                elif row.get('existing_hidden'):
                    row['state'] = 'failed'
                    row['error'] = '公司名称已存在但无权访问；未创建重复主体'
                    row['disposition'] = 'skip'
                elif row.get('state') in ('failed', 'skipped'):
                    row['disposition'] = 'skip'
                else:
                    row['disposition'] = 'create'
            summary = self._summary(analysis, same_name_policy, existing_policy)
            if summary['objects_new'] + summary['objects_reuse'] == 0:
                raise ValueError('没有可写入的对象行：所有行均未通过校验或被跳过；本次未生成预览')
            rows = [row for row in analysis['rows']
                    if row.get('disposition') in ('create', 'reuse')]
            details = analysis['details']
            mapping_hash, options_hash, plan_hash = plan_hashes(
                analysis['filename'], analysis['file_sha256'], analysis['structure'],
                {'source_name': source_name, 'same_name_policy': same_name_policy,
                 'existing_policy': existing_policy, 'mapping_hints': options['mapping_hints']},
                rows, details, summary)
            plan = {'file_sha256': analysis['file_sha256'], 'filename': analysis['filename'],
                    'file_id': file_id, 'source_name': source_name,
                    'mapping_hash': mapping_hash, 'options_hash': options_hash,
                    'plan_hash': plan_hash, 'row_count': len(rows),
                    'rows': rows, 'details': details, 'summary': summary,
                    'destinations': analysis['destinations'],
                    'validation': analysis['validation'],
                    'associations': analysis['associations'],
                    'unsupported': analysis['unsupported'],
                    'ignored': analysis['ignored'], 'conflicts': analysis['conflicts'],
                    'mapping': analysis['mapping'], 'structure': analysis['structure'],
                    'document_parse': document_parse}
            if len(json.dumps(plan, ensure_ascii=False, default=str).encode()) > MAX_PLAN_BYTES:
                raise ValueError('逐行明细过大，请按来源或工作表拆分文件后导入；本次未写入')
            batch = self._reuse_or_create_batch(
                cur, principal, plan, file_id, source_name, analysis, mapping_hints,
                document_parse, file_size if file_size is not None else len(content))
            if batch['state'] == 'already_imported':
                return {**base, 'state': 'already_imported', 'reuse': 'already_imported',
                        'batch_code': batch['batch_code'],
                        'batch_state': batch['batch_state'],
                        'result': batch['result'],
                        'message': (f'该文件与本次映射此前已导入（批次 {batch["batch_code"]}，'
                                    f'状态 {batch["batch_state"]}）；未重复创建对象，也未生成新令牌。'
                                    '该批次结果可查询；如需补充资料，请先修改文件或映射后重新预览。')}
            if batch['state'] in ('reused_preview', 'new'):
                # Content identity is the file hash. A newer preview of the same
                # content supersedes older pending ones, whatever batch they belong
                # to, so a stale token can never execute an older mapping or range.
                cur.execute("""UPDATE mail_prospect_previews SET state='cancelled',
                        payload=COALESCE(payload,'{}'::jsonb) || '{"superseded": true}'::jsonb,
                        updated_at=NOW()
                    WHERE operation='import_roster' AND actor_userid=%s AND state='pending'
                      AND payload->>'file_sha256'=%s""",
                            (principal.userid, batch['hashes']['file_sha256']))
            hashes = batch['hashes']
            token = 'ri.' + uuid.uuid4().hex
            digest = hashlib.sha256(token.encode()).hexdigest()
            expires = datetime.now(timezone.utc) + PREVIEW_TTL
            scope = {'batch_code': batch['batch_code'], 'actor_userid': principal.userid,
                     'file_id': hashes['file_id'], 'file_sha256': hashes['file_sha256'],
                     'mapping_hash': hashes['mapping_hash'],
                     'options_hash': hashes['options_hash'],
                     'plan_hash': hashes['plan_hash'], 'row_count': hashes['row_count']}
            cur.execute('''INSERT INTO mail_prospect_previews
                (token_hash,actor_userid,operation,scope_hash,payload,expires_at)
                VALUES (%s,%s,'import_roster',%s,%s,%s)''',
                (digest, principal.userid, hashes['plan_hash'], Jsonb(scope), expires))
        preview = self._preview_payload(analysis, summary, document_parse)
        return {'type': 'result', 'state': 'roster_preview', 'confirmation_token': token,
                'batch_code': batch['batch_code'], 'scope_hash': hashes['plan_hash'],
                'reuse': batch['state'], 'expires_at': expires.isoformat(), 'preview': preview,
                'file_id': file_id, 'filename': analysis['filename'],
                'file_sha256': analysis['file_sha256'], 'document_parse': document_parse,
                'message': ('名单导入预览，尚未写入。确认后只写入邮件模块待触达表、联系人、来源与扩展资料；'
                            '不写CRM客户/联系人/线索/销售活动/商机，不生成、保存或发送邮件，'
                            '不直接写智能表格。负责人未分配时保持为空，不默认归给操作者。')}

    # ---------- confirm ----------
    def confirm(self, principal, token):
        if not TOKEN_RE.fullmatch(str(token or '')):
            raise ValueError('确认令牌格式无效；请重新预览')
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM mail_prospect_previews WHERE token_hash=%s FOR UPDATE',
                        (digest,))
            preview = cur.fetchone()
            if not preview or preview['actor_userid'] != principal.userid:
                raise ValueError('未找到本人的名单导入预览；请重新预览')
            if preview['state'] == 'confirmed':
                return {'type': 'result', 'state': 'already_confirmed',
                        'result': preview.get('result') or {},
                        'message': '该名单导入已确认，未重复写入。'}
            if preview['state'] == 'cancelled':
                if (preview.get('payload') or {}).get('superseded'):
                    raise ValueError('该预览已被同内容的后续预览取代；请使用最新一次预览的令牌确认')
                raise ValueError('该预览已取消；请重新核对后再预览')
            if preview['expires_at'] <= datetime.now(timezone.utc):
                cur.execute("UPDATE mail_prospect_previews SET state='cancelled',updated_at=NOW() "
                            'WHERE token_hash=%s', (digest,))
                raise ValueError('预览已过期，请重新核对；本次未写入')
            scope = preview['payload'] or {}
            batch_code = str(scope.get('batch_code') or '')
            fresh = self.principal_loader(principal.userid)
            if not fresh or fresh.userid != principal.userid:
                raise ValueError('操作者身份已变化；本次未写入，请重新登录后预览')
            cur.execute('SELECT * FROM mail_import_batches WHERE batch_code=%s FOR UPDATE',
                        (batch_code,))
            batch = cur.fetchone()
            if not batch:
                raise ValueError('导入批次不存在或已被清理；请重新预览')
            if batch['actor_userid'] != principal.userid:
                raise ValueError('导入批次不属于当前操作者；本次未写入')
            if batch['state'] == 'cancelled':
                raise ValueError('该名单导入批次已取消；旧预览不能继续确认')
            if batch['state'] in ('imported', 'partially_failed'):
                result = batch.get('result') or {}
                cur.execute("UPDATE mail_prospect_previews SET state='confirmed',result=%s,"
                            'updated_at=NOW() WHERE token_hash=%s', (Jsonb(result), digest))
                return {'type': 'result', 'state': 'already_imported', 'result': result,
                        'message': '该批次已导入；未重复创建对象，也未重复追加联系人。'}
            mismatches = binding_mismatches(scope, batch)
            if mismatches:
                raise ValueError('确认范围与批次不一致（' + '、'.join(mismatches) +
                                 '）；映射或内容已变化，请重新预览')
            cur.execute("SELECT to_regclass('mail_prospect_sources') AS name")
            if not cur.fetchone()['name']:
                raise ValueError('来源关联表尚未迁移（sql/033_mail_prospect_sources.sql）；'
                                 '本次未写入，请管理员执行迁移后重试')
            cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',
                        ('mail-roster:' + batch['file_sha256'],))
            plan = batch['plan']
            outcome = self._apply_plan(cur, fresh, batch, plan)
            state = 'imported' if not outcome['counts'].get('failed') else 'partially_failed'
            result = {'batch_code': batch_code, 'state': state, **outcome}
            cur.execute('''UPDATE mail_import_batches SET state=%s,result=%s,updated_at=NOW(),
                    confirmed_at=NOW() WHERE batch_code=%s''',
                        (state, Jsonb(result), batch_code))
            cur.execute("UPDATE mail_prospect_previews SET state='confirmed',result=%s,"
                        'updated_at=NOW() WHERE token_hash=%s', (Jsonb(result), digest))
            audit(principal.userid, 'mail:prospect', 'roster_imported', 'ok', batch_code, conn=conn)
        return {'type': 'result', **result, 'state': 'roster_imported',
                'batch_state': result.get('state'),
                'external_write': '待同步邮件跟进表；未创建客户、线索、联系人、销售活动或商机',
                'message': (f'名单导入完成：新建 {result["counts"].get("created", 0)}，'
                            f'复用 {result["counts"].get("reused", 0)}，'
                            f'失败 {result["counts"].get("failed", 0)}。'
                            '失败行单独保留原因；成功行不回滚。负责人未分配时保持为空。')}

    def cancel(self, principal, token='', *, batch_code=''):
        token, batch_code = str(token or '').strip(), str(batch_code or '').strip()
        if bool(token) == bool(batch_code):
            raise ValueError('取消须单独提供原令牌或 import_batch_id，不能混用')
        if token and not TOKEN_RE.fullmatch(token):
            raise ValueError('取消令牌格式无效；可改用原名单批次编号 import_batch_id')
        if batch_code and (len(batch_code) > 100 or not re.fullmatch(r'MI-[A-Za-z0-9-]+', batch_code)):
            raise ValueError('名单导入批次编号无效')
        fresh = self.principal_loader(principal.userid)
        if not fresh or fresh.userid != principal.userid:
            raise ValueError('操作者身份已变化；未取消，请重新核对身份')
        with self.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            # Same order as confirm: preview lock before batch lock. No latest-batch lookup.
            if token:
                digest = hashlib.sha256(token.encode()).hexdigest()
                cur.execute("SELECT * FROM mail_prospect_previews WHERE token_hash=%s AND actor_userid=%s AND operation='import_roster' FOR UPDATE",
                            (digest, fresh.userid))
                preview = cur.fetchone()
                previews = [preview] if preview else []
                if preview:
                    batch_code = str((preview.get('payload') or {}).get('batch_code') or '')
            else:
                cur.execute("SELECT * FROM mail_prospect_previews WHERE actor_userid=%s AND operation='import_roster' AND payload->>'batch_code'=%s ORDER BY token_hash FOR UPDATE",
                            (fresh.userid, batch_code))
                previews = cur.fetchall()
            if not previews or any(p['actor_userid'] != fresh.userid for p in previews):
                raise ValueError('未找到本人的名单导入预览；请核对原批次编号，未取消任何对象')
            cur.execute('SELECT * FROM mail_import_batches WHERE batch_code=%s AND actor_userid=%s FOR UPDATE',
                        (batch_code, fresh.userid))
            batch = cur.fetchone()
            if not batch or batch['actor_userid'] != fresh.userid:
                raise ValueError('未找到本人的名单导入批次；未取消任何对象')
            if batch['state'] in ('imported', 'partially_failed'):
                return {'type':'result','state':'already_processed','batch_code':batch_code,
                        'message':'该批次已经处理，不能通过取消预览撤销；已录入资料未删除。'}
            if batch['state'] == 'cancelled':
                return {'type':'result','state':'already_cancelled','batch_code':batch_code,
                        'message':'该名单预览已取消，未重复处理。'}
            if batch['state'] != 'preview':
                raise ValueError('批次当前状态不允许取消；请查询原批次结果')
            query = "UPDATE mail_prospect_previews SET state='cancelled',updated_at=NOW() WHERE actor_userid=%s AND operation='import_roster' AND payload->>'batch_code'=%s AND state='pending'"
            params = (fresh.userid, batch_code)
            if token:
                query += ' AND token_hash=%s'
                params += (digest,)
            cur.execute(query, params)
            cur.execute("UPDATE mail_import_batches SET state='cancelled',updated_at=NOW() WHERE batch_code=%s AND actor_userid=%s AND state='preview'",
                        (batch_code, fresh.userid))
            audit(fresh.userid, 'mail:prospect', 'roster_cancelled', 'ok', batch_code, conn=conn)
        return {'type':'result','state':'roster_cancelled','batch_code':batch_code,
                'message':'已取消该名单导入预览；未写入待触达对象，未删除已有资料。'}

    # ---------- helpers ----------
    @staticmethod
    def _document_parse_summary(cached):
        if not cached:
            return {'reused': False,
                    'reason': '尚无缓存解析结果；未触发外部解析，仅用最小单元格读取补齐工作表与坐标'}
        blocks = cached.get('blocks') or []
        roles = {}
        for block in blocks:
            role = (block.get('location') or {}).get('role') or 'text'
            roles[role] = roles.get(role, 0) + 1
        return {'reused': True, 'engine': cached.get('engine') or '',
                'block_count': len(blocks), 'roles': roles,
                'warnings': (cached.get('warnings') or [])[:10],
                'note': ('已复用 utide_read_file 缓存解析；缓存块不含工作表名与单元格坐标，'
                         '这些位置由最小读取补齐，未重复调用解析服务')}

    def _existing_index(self, cur, principal, rows):
        keys = sorted({company_key(row.get('company_name')) for row in rows
                       if row.get('company_name')})
        if not keys:
            return {}
        cur.execute('''SELECT p.id,p.prospect_code,p.company_name,p.created_by,p.owner_userid,
                p.source_id,
                (SELECT COUNT(*) FROM mail_prospect_sources s WHERE s.prospect_id=p.id) AS source_count,
                (SELECT string_agg(DISTINCT COALESCE(NULLIF(s.source_name,''),s.source_id),'、')
                   FROM mail_prospect_sources s WHERE s.prospect_id=p.id) AS source_names
            FROM mail_prospects p WHERE p.company_key=ANY(%s)
            ORDER BY p.id''', (keys,))
        index = {}
        for item in cur.fetchall():
            item = dict(item)
            key = company_key(item['company_name'])
            visible = can_see(principal, item)
            for row in rows:
                if company_key(row.get('company_name')) != key:
                    continue
                if visible:
                    row['existing_prospect_code'] = item['prospect_code']
                    row['existing_sources'] = item.get('source_names') or ''
                    row['existing_source_count'] = item.get('source_count') or 0
                else:
                    # Do not disclose another salesperson's object or its sources.
                    row['existing_hidden'] = True
        return index

    def _summary(self, analysis, same_name_policy, existing_policy):
        rows = analysis['rows']
        counts = {}
        for row in rows:
            counts[row['state']] = counts.get(row['state'], 0) + 1
        create = sum(1 for row in rows if row.get('disposition') == 'create')
        reuse = sum(1 for row in rows if row.get('disposition') == 'reuse')
        return {'rows_total': len(rows), 'rows_ready': counts.get('ready', 0),
                'rows_needs_review': counts.get('needs_review', 0),
                'rows_failed': counts.get('failed', 0),
                'rows_skipped': counts.get('skipped', 0),
                'objects_new': create, 'objects_reuse': reuse,
                'contacts_total': sum(len(row.get('contacts') or []) for row in rows
                                      if row.get('disposition') in ('create', 'reuse')),
                'candidate_contacts': sum(len(row.get('candidates') or []) for row in rows),
                'details_total': len(analysis['details']),
                'unlinked_details': analysis['unlinked_count'],
                'same_name_policy': same_name_policy, 'existing_policy': existing_policy,
                'destinations': analysis['destinations'],
                'validation': analysis['validation'],
                'associations': analysis['associations'],
                'complete': analysis['complete'], 'review_required': analysis['review_required']}

    def _preview_payload(self, analysis, summary, document_parse):
        return {
            'sheets': [{'name': item['name'], 'role': item['role'],
                        'header_row': item['header_row'], 'headers': item['headers'][:30],
                        'row_count': item['row_count'], 'reason': item['reason']}
                       for item in analysis['structure']],
            'mapping': analysis['mapping'], 'summary': summary,
            'destinations': analysis['destinations'], 'validation': analysis['validation'],
            'associations': analysis['associations'], 'conflicts': analysis['conflicts'],
            'unsupported': analysis['unsupported'], 'ignored': analysis['ignored'],
            'document_parse': document_parse, 'complete': analysis['complete'],
            'review_required': analysis['review_required'],
            'crm_writes': False, 'email_sends': False, 'smart_sheet_direct_writes': False,
            'note': ('确认后仅写入邮件模块；不写CRM，不发信，不新增智能表格列。'
                     '原文件、工作表、行列位置与字段去向随批次保存，可追溯。'),
        }

    def _reuse_or_create_batch(self, cur, principal, plan, file_id, source_name,
                               analysis, mapping_hints, document_parse, file_size):
        """Reuse only a batch that matches the full confirmation scope.

        Filename and file name equality are not content identity: the reuse key
        is actor + content hash + mapping + options + plan + row count + file_id.
        Any difference creates a new batch, so a new token can never be issued
        against a batch that stores different hashes.
        """
        cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',
                    ('mail-roster-preview:' + principal.userid + ':' +
                     plan['file_sha256'],))
        cur.execute('''SELECT batch_code,state,mapping_hash,options_hash,plan_hash,
                row_count,file_id,file_sha256,result FROM mail_import_batches
            WHERE actor_userid=%s AND file_sha256=%s AND mapping_hash=%s
              AND options_hash=%s AND plan_hash=%s AND row_count=%s AND file_id=%s
              AND state IN ('preview','imported','partially_failed')
            ORDER BY created_at DESC LIMIT 1 FOR UPDATE''',
                    (principal.userid, plan['file_sha256'], plan['mapping_hash'],
                     plan['options_hash'], plan['plan_hash'], plan['row_count'], file_id))
        found = cur.fetchone()
        if found:
            hashes = {key: found[key] for key in BINDING_KEYS}
            if found['state'] in ('imported', 'partially_failed'):
                return {'batch_code': found['batch_code'], 'state': 'already_imported',
                        'batch_state': found['state'], 'result': found.get('result') or {},
                        'hashes': hashes}
            return {'batch_code': found['batch_code'], 'state': 'reused_preview',
                    'hashes': hashes}
        cur.execute("SELECT nextval('mail_import_batch_seq') AS number")
        number = cur.fetchone()['number']
        batch_code = f"MI-{datetime.now(timezone.utc):%Y%m%d}-{number:06d}"
        cur.execute('''INSERT INTO mail_import_batches
            (batch_code,actor_userid,operation,file_id,file_sha256,filename,file_bytes,
             source_name,sheet_count,row_count,mapping_hash,options_hash,plan_hash,plan,
             mapping_hints,summary,destinations,document_parse)
            VALUES (%s,%s,'import_roster',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                    (batch_code, principal.userid, file_id, plan['file_sha256'],
                     plan['filename'], int(file_size or 0), source_name,
                     len(analysis['structure']), plan['row_count'], plan['mapping_hash'],
                     plan['options_hash'], plan['plan_hash'], Jsonb(plan),
                     Jsonb(mapping_hints or {}), Jsonb(plan['summary']),
                     Jsonb(analysis['destinations']), Jsonb(document_parse)))
        return {'batch_code': batch_code, 'state': 'new',
                'hashes': {'file_sha256': plan['file_sha256'],
                           'mapping_hash': plan['mapping_hash'],
                           'options_hash': plan['options_hash'],
                           'plan_hash': plan['plan_hash'],
                           'row_count': plan['row_count'], 'file_id': file_id}}

    # ---------- write path ----------
    def _apply_plan(self, cur, principal, batch, plan):
        batch_code = batch['batch_code']
        counts = {'created': 0, 'reused': 0, 'failed': 0, 'skipped': 0,
                  'candidate': 0, 'details_linked': 0,
                  'contacts_added': 0, 'sources_added': 0}
        saved = {}
        issues = []
        for index, row in enumerate(plan['rows']):
            origin = {'sheet': row['sheet'], 'row': row['row'], 'kind': row.get('kind') or 'main'}
            if row.get('disposition') not in ('create', 'reuse'):
                state = 'failed' if row.get('state') == 'failed' else 'skipped'
                self._save_import_row(cur, batch_code, origin, state, None, row, row.get('error') or '')
                counts[state] = counts.get(state, 0) + 1
                continue
            savepoint = f'row_{index}'
            cur.execute('SAVEPOINT ' + savepoint)
            try:
                prospect, state, written = self._write_row(cur, principal, batch, row)
                cur.execute('RELEASE SAVEPOINT ' + savepoint)
                counts[state] += 1
                counts['contacts_added'] += written['contacts_added']
                counts['sources_added'] += written['sources_added']
                saved[row.get('entity_key') or f'row:{row["sheet"]}:{row["row"]}'] = prospect
                issues.extend(written['issues'])
            except Exception as error:
                cur.execute('ROLLBACK TO SAVEPOINT ' + savepoint)
                message = self._row_error(error)
                self._save_import_row(cur, batch_code, origin, 'failed', None, row, message)
                counts['failed'] += 1
        for detail in plan.get('details') or []:
            if detail.get('kind') == 'raw':
                self._save_import_row(cur, batch_code,
                                      {'sheet': detail['sheet'], 'row': detail['row'],
                                       'kind': detail.get('kind') or 'raw'},
                                      'skipped', None, detail,
                                      '原始记录原样保留；未映射为公司字段')
                counts['skipped'] += 1
                continue
            target = saved.get(detail.get('target_entity_key') or '')
            if detail.get('match') == 'code' and target:
                self._save_import_row(cur, batch_code,
                                      {'sheet': detail['sheet'], 'row': detail['row'],
                                       'kind': detail.get('kind') or 'detail'},
                                      'reused', target, detail, '')
                counts['details_linked'] += 1
            elif detail.get('match') == 'name_candidate' or detail.get('candidate'):
                self._save_import_row(cur, batch_code,
                                      {'sheet': detail['sheet'], 'row': detail['row'],
                                       'kind': detail.get('kind') or 'detail'},
                                      'candidate', None, detail,
                                      '仅名称候选或主体待核；未挂接为已确认联系人/证据')
                counts['candidate'] += 1
            elif detail.get('match') == 'code':
                self._save_import_row(cur, batch_code,
                                      {'sheet': detail['sheet'], 'row': detail['row'],
                                       'kind': detail.get('kind') or 'detail'},
                                      'skipped', None, detail,
                                      '所属主表行未写入或无权访问；明细原值保留在批次记录，未挂接')
                counts['skipped'] += 1
            else:
                self._save_import_row(cur, batch_code,
                                      {'sheet': detail['sheet'], 'row': detail['row'],
                                       'kind': detail.get('kind') or 'detail'},
                                      'skipped', None, detail,
                                      '缺少可用文件内编号；原值保留在批次记录')
                counts['skipped'] += 1
        verification = self._verify(cur, plan, saved)
        return {'counts': counts, 'verification': verification, 'issues': issues[:100],
                'destinations': plan.get('destinations') or {},
                'complete': bool(plan.get('summary', {}).get('complete')),
                'review_required': bool(plan.get('summary', {}).get('review_required'))}

    def _write_row(self, cur, principal, batch, row):
        batch_code = batch['batch_code']
        key = company_key(row['company_name'])
        cur.execute('''SELECT id,prospect_code,company_name,company_key,created_by,owner_userid,
                source_id,source_ref,score_snapshot,extended_data
            FROM mail_prospects WHERE company_key=%s FOR UPDATE''', (key,))
        existing = cur.fetchone()
        if row.get('disposition') == 'reuse':
            if not existing:
                raise ImportRowError('原待触达对象已变化；本行未复用，请重新预览确认主体')
            if not can_see(principal, dict(existing)):
                raise ImportRowError('无权访问原待触达对象；本行未写入')
            prospect = self._append_existing(cur, principal, batch, row, dict(existing))
            state = 'reused'
        else:
            if existing:
                raise ImportRowError('该公司已被其他操作创建（' + existing['prospect_code'] +
                                     '）；本行未重复创建，请重新预览确认复用')
            prospect = self._create_prospect(cur, principal, batch, row, key)
            state = 'created'
        sources_added = self._write_sources(cur, principal, batch, row, prospect['id'])
        contacts_added, contact_issues = self._write_contacts(cur, row, prospect['id'])
        self._write_extended(cur, batch, row, prospect['id'])
        if contact_issues:
            row.setdefault('warnings', []).extend(contact_issues)
        self._save_import_row(
            cur, batch_code, {'sheet': row['sheet'], 'row': row['row'], 'kind': 'main'},
            state, prospect,
            {'company_name': row['company_name'], 'entity_key': row.get('entity_key'),
             'external_code': row.get('external_code') or '',
             'disposition': row.get('disposition'), 'fields': row.get('fields') or {},
             'warnings': row.get('warnings') or [], 'issue_count': len(contact_issues),
             'subject_confirmed': False}, '')
        return ({'id': prospect['id'], 'prospect_code': prospect['prospect_code']}, state,
                {'contacts_added': contacts_added, 'sources_added': sources_added,
                 'issues': contact_issues})

    def _create_prospect(self, cur, principal, batch, row, key):
        cur.execute("SELECT nextval('mail_prospect_seq') AS number")
        number = cur.fetchone()['number']
        code = f"MP-{datetime.now(timezone.utc):%Y%m%d}-{number:06d}"
        sources = self._sources(row, batch['batch_code'])
        first = sources[0] if sources else {}
        evidence = {'origin': 'roster_import', 'batch_code': batch['batch_code'],
                    'file_sha256': batch['file_sha256'], 'filename': batch['filename'],
                    'sheet': row['sheet'], 'row': row['row'],
                    'entity_key': row.get('entity_key') or '',
                    'subject_confirmed': False,
                    'note': '名称相同不证明同一主体；未创建CRM对象'}
        cur.execute('''INSERT INTO mail_prospects
            (id,prospect_code,company_name,company_key,created_by,source_id,source_ref,
             import_batch_id,score_snapshot,evidence,extended_data)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'{}'::jsonb)''',
                    (number, code, row['company_name'], key, principal.userid,
                     first.get('source_id') or '', first.get('source_ref') or '',
                     batch['batch_code'], Jsonb(row.get('score_snapshot') or {}),
                     Jsonb(evidence)))
        cur.execute('''INSERT INTO mail_prospect_events(prospect_id,actor_userid,action,detail)
            VALUES (%s,%s,'roster_imported',%s)''',
                    (number, principal.userid, Jsonb({'batch_code': batch['batch_code'],
                                                      'created': True,
                                                      'sheet': row['sheet'], 'row': row['row']})))
        return {'id': number, 'prospect_code': code}

    def _append_existing(self, cur, principal, batch, row, existing):
        merged, conflicts = merge_score_snapshot(existing.get('score_snapshot') or {},
                                                 row.get('score_snapshot') or {})
        if conflicts:
            row.setdefault('warnings', []).append(
                '评分/查重字段与已有对象不一致，已保留原值：' + '、'.join(sorted(conflicts)))
        changes = {}
        if merged != (existing.get('score_snapshot') or {}):
            changes['score_snapshot'] = Jsonb(merged)
        if changes:
            assignments = ', '.join(f'{key}=%s' for key in changes)
            cur.execute(f'''UPDATE mail_prospects SET {assignments},revision=revision+1,
                    updated_at=NOW() WHERE id=%s''', (*changes.values(), existing['id']))
        cur.execute('''INSERT INTO mail_prospect_events(prospect_id,actor_userid,action,detail)
            VALUES (%s,%s,'roster_imported',%s)''',
                    (existing['id'], principal.userid,
                     Jsonb({'batch_code': batch['batch_code'], 'created': False,
                            'sheet': row['sheet'], 'row': row['row'],
                            'reuse_basis': 'normalized_name', 'subject_confirmed': False,
                            'score_conflicts': conflicts})))
        return {'id': existing['id'], 'prospect_code': existing['prospect_code']}

    def _write_contacts(self, cur, row, prospect_id):
        added, issues = 0, []
        for contact in row.get('contacts') or []:
            email = contact.get('email') or ''
            if email:
                cur.execute('''SELECT contact_name FROM mail_prospect_contacts
                    WHERE prospect_id=%s AND email=%s''', (prospect_id, email))
                same = cur.fetchone()
                if same:
                    if same['contact_name'] and contact.get('name') and \
                            same['contact_name'] != contact['name']:
                        issues.append(f'邮箱 {email} 已存在但姓名不同（已有 {same["contact_name"]}）；'
                                      '未覆盖，已保留原值待核对')
                    continue
            else:
                cur.execute('''SELECT 1 FROM mail_prospect_contacts
                    WHERE prospect_id=%s AND email='' AND contact_name=%s''',
                            (prospect_id, contact.get('name') or ''))
                if cur.fetchone():
                    continue
            cur.execute('''INSERT INTO mail_prospect_contacts
                (prospect_id,contact_name,email,title,role,phone,verified,evidence)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)''',
                        (prospect_id, contact.get('name') or '', email,
                         contact.get('title') or '', contact.get('role') or '',
                         contact.get('phone') or '', bool(contact.get('verified')),
                         Jsonb({'origin': 'roster_import',
                                'source': contact.get('evidence') or {}})))
            added += 1
        return added, issues

    def _sources(self, row, batch_code):
        result = []
        for item in row.get('sources') or []:
            canonical = canonical_source(item.get('source_id'), item.get('source_name'))
            if not canonical['source_id']:
                continue
            result.append({**canonical,
                           'source_ref': item.get('source_ref') or row.get('source_ref') or '',
                           'import_batch_id': batch_code})
        return result

    def _write_sources(self, cur, principal, batch, row, prospect_id):
        sources = self._sources(row, batch['batch_code'])
        if not sources:
            return 0
        before = 0
        cur.execute('SELECT COUNT(*) AS n FROM mail_prospect_sources WHERE prospect_id=%s',
                    (prospect_id,))
        before = cur.fetchone()['n']
        ProspectService._attach_sources(cur, prospect_id, sources, principal.userid)
        cur.execute('SELECT COUNT(*) AS n FROM mail_prospect_sources WHERE prospect_id=%s',
                    (prospect_id,))
        return max(0, cur.fetchone()['n'] - before)

    def _write_extended(self, cur, batch, row, prospect_id):
        record = {'batch_code': batch['batch_code'], 'file_sha256': batch['file_sha256'],
                  'filename': batch['filename'], 'sheet': row['sheet'], 'row': row['row'],
                  'entity_key': row.get('entity_key') or '',
                  'source_ref': row.get('source_ref') or '',
                  'fields': row.get('fields') or {},
                  'cells': row.get('attributes') or [],
                  'score_snapshot': row.get('score_snapshot') or {},
                  'linked_details': row.get('linked_details') or [],
                  'candidates': row.get('candidates') or [],
                  'warnings': row.get('warnings') or [],
                  'subject_confirmed': False,
                  'only_preserved': bool(row.get('attributes')),
                  'imported_at': datetime.now(timezone.utc).isoformat()}
        cur.execute('''UPDATE mail_prospects SET extended_data=jsonb_set(
                COALESCE(extended_data,'{}'::jsonb),'{imports}',
                COALESCE(extended_data->'imports','[]'::jsonb) || %s::jsonb),
                revision=revision+1,updated_at=NOW() WHERE id=%s''',
                    (Jsonb([record]), prospect_id))

    @staticmethod
    def _save_import_row(cur, batch_code, origin, state, prospect, payload, error):
        cur.execute('''INSERT INTO mail_import_rows
            (batch_code,sheet,row_number,kind,state,prospect_id,prospect_code,external_code,
             error,payload)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (batch_code,sheet,row_number,kind) DO UPDATE SET
                state=EXCLUDED.state,prospect_id=EXCLUDED.prospect_id,
                prospect_code=EXCLUDED.prospect_code,external_code=EXCLUDED.external_code,
                error=EXCLUDED.error,payload=EXCLUDED.payload,updated_at=NOW()''',
                    (batch_code, origin['sheet'], origin['row'], origin.get('kind') or 'main',
                     state, (prospect or {}).get('id'),
                     (prospect or {}).get('prospect_code') or '',
                     (payload or {}).get('external_code') or '', error[:2000],
                     Jsonb(payload or {})))

    def _verify(self, cur, plan, saved):
        ids = [item['id'] for item in saved.values() if item.get('id')]
        problems = []
        if ids:
            cur.execute('''SELECT id,company_name,prospect_code FROM mail_prospects
                WHERE id=ANY(%s)''', (ids,))
            stored = {item['id']: dict(item) for item in cur.fetchall()}
            for row in plan['rows']:
                prospect = saved.get(row.get('entity_key') or '')
                if not prospect:
                    continue
                current = stored.get(prospect['id'])
                if not current:
                    problems.append({'row': [row['sheet'], row['row']],
                                     'reason': '写入后未读到对象'})
                elif current['company_name'].strip() != row['company_name'].strip():
                    problems.append({'row': [row['sheet'], row['row']],
                                     'reason': '公司名称回读不一致',
                                     'stored': current['company_name']})
                elif not row.get('external_code') and not row.get('fields'):
                    problems.append({'row': [row['sheet'], row['row']],
                                     'reason': '无结构化字段可核对'})
        destinations = plan.get('destinations') or {}
        return {'checked_objects': len(ids), 'problems': problems[:100],
                'problem_total': len(problems),
                'unassigned_business_cells': destinations.get('unassigned_business_cells'),
                'extended_cells': destinations.get('extended_cells'),
                'needs_review_total': destinations.get('needs_review_total'),
                'note': ('已核对公司名称回读与字段去向；扩展资料仅原样保留，'
                         '未表示已解释或已确认主体')}

    @staticmethod
    def _row_error(error):
        text = str(error).strip()
        if isinstance(error, (ImportRowError, ValueError)) and 0 < len(text) <= 300:
            return text
        name = type(error).__name__
        if 'UniqueViolation' in name:
            return '数据唯一约束冲突；本行未写入，其他行已保留。请重新预览核对主体与联系人'
        return ('系统未完成该行写入；其他行已保留。请按批次编号联系管理员核对日志'
                f'（错误类型：{name}）')
