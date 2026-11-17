"""事实契约守卫：只做谓词求值，不联网、不查库、不写库、不调用模型。

调用方负责从权威记录投影事实（本模块的 facts_for_* 只接收已加载的行），
check_guard 仅判断“现有事实是否足以放行”，不替代执行事务内的锁与 CAS。
"""
from dataclasses import dataclass
from datetime import datetime

DRAFT_SAVE = 'draft_save'
DRAFT_CREATE = 'draft_create'
DRAFT_UPDATE = 'draft_update'
SEND_BATCH_APPROVE = 'send_batch_approve'
CONTRACT_VERSION = 'fact-contract-v2'

CONTRACTS = {
    DRAFT_SAVE: ('actor_identity', 'permission', 'approval', 'draft_snapshot', 'db_binding', 'target_ownership'),
    DRAFT_CREATE: ('actor_identity', 'permission', 'approval', 'db_binding', 'target_ownership'),
    DRAFT_UPDATE: ('actor_identity', 'permission', 'approval', 'draft_snapshot', 'db_binding', 'target_ownership'),
    SEND_BATCH_APPROVE: ('actor_identity', 'permission', 'approval', 'batch_binding', 'items_ready', 'send_window'),
}

REASON_MESSAGES = {
    'identity_scope_mismatch': '身份与本次操作不一致，已拒绝；请重新从本人会话发起。',
    'identity_unverified': '本次身份来源未经可信通道校验，已拒绝。',
    'permission_denied': '当前账号没有该邮箱/对象的操作权限，已拒绝；请联系管理员核对授权。',
    'mailbox_binding_mismatch': '请求邮箱与本人绑定邮箱不一致，已拒绝；请使用本人邮箱重试。',
    'approval_absent': '缺少本次动作的确认凭证，已拒绝；请先预览并确认。',
    'approval_expired': '确认已过期，已拒绝；请重新预览并确认。',
    'approval_consumed': '该确认已被使用，已拒绝；请读取当前状态，不重复提交。',
    'approval_intent_mismatch': '确认凭证批准的动作与本次动作不一致，已拒绝；请重新预览。',
    'approval_actor_mismatch': '确认凭证属于其他账号，已拒绝。',
    'approval_scope_mismatch': '确认凭证绑定的对象/版本与当前内容不一致，已拒绝；请重新预览。',
    'draft_not_found': '目标草稿不存在或已替换，已拒绝；请先读取当前版本。',
    'draft_revision_missing': '缺少原稿版本信息，已拒绝；请先只读核对。',
    'draft_lineage_conflict': '原稿存在关联新版或未决更新，已拒绝；请先只读核对关联版本。',
    'draft_already_started': '该操作已被领取或已执行，拒绝重复写入；请查看状态。',
    'target_changed': '客户或联系方式已变更，已拒绝；请重新审核。',
    'batch_not_reviewable': '批次当前状态不允许批准，已拒绝；请重新预览。',
    'batch_items_not_ready': '批次中有邮件未处于可发送预览态，已拒绝；请重新预览整批。',
    'send_disabled': '发送开关未启用，已拒绝；本次未发送。',
    'batch_deadline_passed': '审批有效期已过，已拒绝；请重新预览并确认。',
}


@dataclass(frozen=True)
class Fact:
    name: str
    value: dict | None
    source: str
    scope: str
    observed_at: datetime
    version: str = ''
    expires_at: datetime | None = None
    state: str = 'known'          # known | unknown | absent
    evidence: str = ''


@dataclass(frozen=True)
class GuardResult:
    allowed: bool
    missing_facts: tuple
    failed_predicates: tuple
    unknown_facts: tuple
    reason_codes: tuple
    evidence_refs: tuple
    contract_version: str

    def as_dict(self):
        return {
            'allowed': self.allowed,
            'missing_facts': list(self.missing_facts),
            'failed_predicates': list(self.failed_predicates),
            'unknown_facts': list(self.unknown_facts),
            'reason_codes': list(self.reason_codes),
            'evidence_refs': list(self.evidence_refs),
            'contract_version': self.contract_version,
            'next_steps': [REASON_MESSAGES.get(code, code) for code in self.reason_codes],
        }


def _actor(fact, ctx):
    value = fact.value or {}
    codes = []
    if value.get('verified') is not True:
        codes.append('identity_unverified')
    if value.get('userid') != ctx.get('actor'):
        codes.append('identity_scope_mismatch')
    return codes


def _permission(fact, ctx):
    value = fact.value or {}
    codes = []
    if not value.get('allowed'):
        codes.append('permission_denied')
    if value.get('address') != ctx.get('mailbox'):
        codes.append('mailbox_binding_mismatch')
    if value.get('owner') != ctx.get('actor'):
        codes.append('permission_denied')
    return codes


def _approval(fact, ctx):
    value = fact.value or {}
    codes = []
    if value.get('intent') != ctx.get('intent'):
        codes.append('approval_intent_mismatch')
    if value.get('actor') != ctx.get('actor'):
        codes.append('approval_actor_mismatch')
    if value.get('used'):
        codes.append('approval_consumed')
    expires = fact.expires_at or value.get('expires_at')
    if expires is None:
        codes.append('expiry_missing')
    elif not isinstance(expires, datetime) or expires.tzinfo is None:
        codes.append('expiry_invalid')
    elif expires <= ctx['now']:
        codes.append('approval_expired')
    if value.get('scope') != ctx.get('scope'):
        codes.append('approval_scope_mismatch')
    return codes


def _draft_snapshot(fact, ctx):
    value = fact.value or {}
    codes = []
    if value.get('related_version'):
        # 真实入口在写入前调用 require_current_draft：存在关联新版或未决更新时不得继续。
        codes.append('draft_lineage_conflict')
    if value.get('state') != 'draft_created':
        codes.append('draft_not_found')
    if not value.get('revision'):
        codes.append('draft_revision_missing')
    return codes


def _db_binding(fact, ctx):
    value = fact.value or {}
    codes = []
    if value.get('state') != 'pending':
        codes.append('draft_already_started')
    expires = fact.expires_at or value.get('expires_at')
    if expires is None:
        codes.append('expiry_missing')
    elif not isinstance(expires, datetime) or expires.tzinfo is None:
        codes.append('expiry_invalid')
    elif expires <= ctx['now']:
        codes.append('approval_expired')
    if value.get('target_hash') != ctx.get('target_hash'):
        codes.append('target_changed')
    return codes


def _target_ownership(fact, ctx):
    value = fact.value or {}
    return [] if value.get('target_hash') == ctx.get('target_hash') else ['target_changed']


def _batch_binding(fact, ctx):
    value = fact.value or {}
    codes = []
    if value.get('state') != 'review':
        codes.append('batch_not_reviewable')
    if value.get('approval_hash') != ctx.get('approval_hash'):
        codes.append('approval_scope_mismatch')
    if value.get('deadline'):
        codes.append('batch_already_started')
    return codes


def _items_ready(fact, ctx):
    value = fact.value or {}
    items = value.get('items') or []
    if not items:
        return ['batch_items_not_ready']
    for item in items:
        if item.get('state') != 'preview':
            return ['batch_items_not_ready']
        if not isinstance(item.get('expires_at'), datetime) or item['expires_at'].tzinfo is None or item['expires_at'] <= ctx['now']:
            return ['batch_items_not_ready']
    return []


def _send_window(fact, ctx):
    value = fact.value or {}
    codes = []
    if not value.get('enabled'):
        codes.append('send_disabled')
    deadline = value.get('deadline')
    if deadline is not None and deadline <= ctx['now']:
        codes.append('batch_deadline_passed')
    return codes


PREDICATES = {
    'actor_identity': _actor,
    'permission': _permission,
    'approval': _approval,
    'draft_snapshot': _draft_snapshot,
    'db_binding': _db_binding,
    'target_ownership': _target_ownership,
    'batch_binding': _batch_binding,
    'items_ready': _items_ready,
    'send_window': _send_window,
}


SOURCES = {
    'actor_identity': {'bridge+agent_users'},
    'permission': {'user_resource_permissions'},
    'approval': {'grant', 'grant+mail_pilot_actions'},
    'draft_snapshot': {'imap.live_snapshot'},
    'db_binding': {'mail_pilot_actions'},
    'target_ownership': {'store.target_snapshot'},
    'batch_binding': {'mail_send_batches'},
    'items_ready': {'mail_send_actions'},
    'send_window': {'env+mail_send_batches'},
}


def check_guard(action, facts, context, contract_version=CONTRACT_VERSION):
    required = CONTRACTS.get(action)
    if required is None:
        raise ValueError('未知动作契约：' + str(action))
    missing, unknown, failed, reasons, evidence = [], [], [], [], []
    for name in required:
        fact = facts.get(name)
        if fact is None or fact.state == 'absent':
            missing.append({'name': name, 'reason': 'absent'})
            reasons.append(name + '_absent')
            continue
        if fact.state == 'unknown' or fact.value is None:
            unknown.append({'name': name, 'source': fact.source})
            reasons.append(name + '_unknown')
            continue
        scope = context.get('scope') or {}
        expected_scope = (context.get('actor') if name == 'actor_identity' else
                          'mail:' + context.get('mailbox', '') if name == 'permission' else
                          str(scope.get('target_id', scope.get('send_batch_id', ''))))
        codes = []
        if not expected_scope or fact.scope != expected_scope:
            codes.append('fact_scope_mismatch')
        if fact.source not in SOURCES[name]:
            codes.append('fact_source_invalid')
        if fact.name != name:
            codes.append('fact_name_mismatch')
        if not isinstance(fact.observed_at, datetime) or fact.observed_at.tzinfo is None or fact.observed_at > context['now']:
            codes.append('fact_observation_invalid')
        expected_version = (context.get('versions') or {}).get(name)
        if name == 'draft_snapshot' and (not fact.version or not expected_version):
            codes.append('fact_version_missing')
        if expected_version is not None and fact.version != expected_version:
            codes.append('fact_version_mismatch')
        if fact.expires_at is not None and (not isinstance(fact.expires_at, datetime) or fact.expires_at.tzinfo is None):
            codes.append('expiry_invalid')
        elif fact.expires_at is not None and fact.expires_at <= context['now']:
            codes.append('fact_expired')
        if fact.state != 'known':
            codes.append('fact_state_invalid')
        codes += PREDICATES[name](fact, context)
        if codes:
            failed.append({'name': name, 'codes': codes})
            reasons.extend(codes)
        if fact.evidence:
            evidence.append(fact.evidence)
    allowed = not (missing or unknown or failed)
    return GuardResult(allowed, tuple(item['name'] for item in missing),
                       tuple(item['name'] for item in failed), tuple(item['name'] for item in unknown),
                       tuple(dict.fromkeys(reasons)), tuple(evidence), contract_version)


def facts_for_draft_save(*, actor, mailbox, permission, approval, draft_row, db_row, target_hash, now, identity_verified=False, target_snapshot=None, related_version=None):
    """Project save facts from authoritative rows. Caller must load them before executing.

    related_version 由调用方从 draft_links 读取后传入；缺失表示未声明，不视为无关联版本。
    """
    scope = {'target_id': str(draft_row['id']), 'target_hash': target_hash}
    draft_value = dict(draft_row or {})
    if related_version is not None:
        draft_value['related_version'] = related_version
    return {
        'actor_identity': Fact('actor_identity', {'userid': actor, 'verified': identity_verified}, 'bridge+agent_users', actor, now),
        'permission': Fact('permission', dict(permission or {}), 'user_resource_permissions', 'mail:' + mailbox, now),
        'approval': Fact('approval', dict(approval or {}), 'grant+mail_pilot_actions', scope['target_id'], now,
                         expires_at=(approval or {}).get('expires_at')),
        'draft_snapshot': Fact('draft_snapshot', draft_value, 'imap.live_snapshot', scope['target_id'], now, version=str((draft_row or {}).get('revision') or '')),
        'db_binding': Fact('db_binding', dict(db_row or {}), 'mail_pilot_actions', scope['target_id'], now,
                           version=str((db_row or {}).get('version', '')), expires_at=(db_row or {}).get('expires_at')),
        'target_ownership': Fact('target_ownership', dict(target_snapshot) if target_snapshot is not None else None, 'store.target_snapshot', scope['target_id'], now),
    }


def facts_for_send_batch_approve(*, actor, mailbox, permission, approval, job, send_rows, enabled, now, identity_verified=False):
    """Project batch-approval facts from mail_send_batches and mail_send_actions rows."""
    approval_hash = (job or {}).get('approval_hash')
    scope = {'send_batch_id': str((job or {}).get('id')), 'approval_hash': approval_hash}
    items = [{'state': row.get('state'), 'expires_at': row.get('expires_at')} for row in (send_rows or [])]
    return {
        'actor_identity': Fact('actor_identity', {'userid': actor, 'verified': identity_verified}, 'bridge+agent_users', actor, now),
        'permission': Fact('permission', dict(permission or {}), 'user_resource_permissions', 'mail:' + mailbox, now),
        'approval': Fact('approval', dict(approval or {}), 'grant', scope['send_batch_id'], now,
                         expires_at=(approval or {}).get('expires_at')),
        'batch_binding': Fact('batch_binding', {k: job.get(k) for k in ('id', 'state', 'approval_hash', 'deadline')},
                             'mail_send_batches', scope['send_batch_id'], now,
                             version=str((job or {}).get('approval_hash', ''))),
        'items_ready': Fact('items_ready', {'items': items}, 'mail_send_actions', scope['send_batch_id'], now),
        'send_window': Fact('send_window', {'enabled': enabled, 'deadline': (job or {}).get('deadline')},
                            'env+mail_send_batches', scope['send_batch_id'], now),
    }
