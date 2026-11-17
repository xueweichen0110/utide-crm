"""动作守卫旁路对照：只计算、只记录，不参与放行。

原业务检查仍是唯一放行依据。本模块在真实入口的同一决策点读取调用方已加载的
权威行，投影为事实契约事实，调用 `check_guard` 得到新守卫结果，并把「原结果 /
新结果 / 差异类型」写入只追加的 JSONL 观察日志。

约束：
- 无数据库、无网络、无邮箱访问；不做业务写入。
- 未设置 `UTIDE_GUARD_SHADOW_LOG` 时完全不启用，不产生任何计算或 I/O。
- 任何异常都被吞掉并降级为一条告警日志，不允许改变原入口的返回值或异常。
- 记录中身份、邮箱、对象编号均做摘要，不保存凭证、授权码或邮件正文。
"""
import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from app.fact_contracts import (CONTRACT_VERSION, DRAFT_CREATE, DRAFT_UPDATE, check_guard,
    facts_for_draft_save)

logger = logging.getLogger('utide.guard.shadow')
ENV_LOG = 'UTIDE_GUARD_SHADOW_LOG'
MAX_RECORD_BYTES = 4096


def enabled():
    return bool(os.getenv(ENV_LOG, '').strip())


def _tag(value):
    if value is None:
        return None
    return hashlib.sha256(str(value).encode('utf-8')).hexdigest()[:16]


def _payload_of(row):
    payload = row.get('payload') or {}
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except (TypeError, ValueError):
            payload = {}
    return payload if isinstance(payload, dict) else {}


def draft_contract(payload):
    """新建与修改使用不同契约：新建不要求已有草稿快照。"""
    return DRAFT_UPDATE if (payload or {}).get('edit_id') else DRAFT_CREATE


def probe_draft(*, actor, mailbox, row, permission, identity_verified=False,
                target_hash=None, draft_revision=None, related_version=None, now=None):
    """投影单封草稿保存/修改的对照结果；返回空字典表示未启用。

    调用方必须已加载 row（mail_pilot_actions 行）并已完成本次请求的身份与权限检查。
    `target_hash` 为执行时重算的当前目标指纹；缺失时按未知事实记录，不伪造成功事实。
    """
    if not enabled():
        return {}
    now = now or datetime.now(timezone.utc)
    payload = _payload_of(row)
    contract = draft_contract(payload)
    identifier = str(row['id'])
    expected_hash = row.get('target_hash')
    scope = {'target_id': identifier, 'target_hash': target_hash or expected_hash}
    approval = {'intent': 'save', 'actor': row.get('actor_userid'), 'scope': scope,
                'used': row.get('state') != 'pending', 'expires_at': row.get('expires_at')}
    draft_row = {'id': identifier, 'state': 'draft_created', 'revision': draft_revision or '',
                 'related_version': related_version}
    db_row = {'id': identifier, 'state': row.get('state'), 'target_hash': expected_hash,
              'expires_at': row.get('expires_at')}
    facts = facts_for_draft_save(actor=actor, mailbox=mailbox, permission=permission, approval=approval,
        draft_row=draft_row, db_row=db_row, target_hash=scope['target_hash'], now=now,
        identity_verified=identity_verified,
        target_snapshot={'target_hash': target_hash} if target_hash is not None else None)
    context = {'actor': actor, 'mailbox': mailbox, 'now': now, 'intent': 'save', 'scope': scope,
               'target_hash': scope['target_hash'],
               'versions': {'draft_snapshot': draft_revision} if draft_revision else {}}
    try:
        result = check_guard(contract, facts, context)
        outcome = result.as_dict()
    except Exception:
        logger.warning('guard shadow evaluation failed; original decision unaffected', exc_info=True)
        return {'enabled': True, 'contract': contract, 'error': 'evaluation_failed',
                'observed_at': now.isoformat()}
    return {'enabled': True, 'contract': contract, 'result': outcome, 'scope': scope,
            'observed_at': now.isoformat(), 'identity_verified': identity_verified,
            'target_known': target_hash is not None, 'draft_revision_known': bool(draft_revision)}


def classify(probe, business_allowed, business_reason=''):
    """差异分类：缺事实造成的差异与逻辑差异分开，不冒充等价。"""
    if not probe or 'result' not in probe:
        return 'not_comparable'
    shadow_allowed = bool(probe['result']['allowed'])
    if not probe.get('target_known') and business_allowed:
        return 'gap_missing_target_fact'
    if shadow_allowed and business_allowed:
        return 'match'
    if shadow_allowed and not business_allowed:
        return 'gap_business_rejected_shadow_allowed'
    if not shadow_allowed and business_allowed:
        if probe['result']['unknown_facts'] or probe['result']['missing_facts']:
            return 'gap_missing_fact'
        return 'guard_denied_original_allowed'
    return 'match'


def record(probe, *, business_result, business_reason='', actor, mailbox, draft_id, extra=None):
    """追加一条观察记录；永不抛出，永不改变业务结果。"""
    if not probe:
        return
    try:
        row = {'event': 'guard_shadow_observation', 'action': probe.get('contract'),
               'original_result': business_result, 'original_reason': business_reason or '',
               'diff_type': classify(probe, business_result in ('claimed', 'allowed'), business_reason),
               'contract_version': CONTRACT_VERSION, 'observed_at': probe.get('observed_at'),
               'identity_verified': probe.get('identity_verified'),
               'guard_allowed': (probe.get('result') or {}).get('allowed'),
               'reason_codes': (probe.get('result') or {}).get('reason_codes', []),
               'missing_facts': (probe.get('result') or {}).get('missing_facts', []),
               'unknown_facts': (probe.get('result') or {}).get('unknown_facts', []),
               'failed_facts': (probe.get('result') or {}).get('failed_facts')
                               or (probe.get('result') or {}).get('failed_predicates', []),
               'actor_tag': _tag(actor), 'mailbox_tag': _tag(mailbox), 'draft_tag': _tag(draft_id),
               'evidence_refs': (probe.get('result') or {}).get('evidence_refs', [])}
        if extra:
            row['extra'] = {k: v for k, v in extra.items() if k in
                            ('write_progress_stage', 'claim_attempted', 'state')}
        line = json.dumps(row, ensure_ascii=False, sort_keys=True)
        if len(line.encode('utf-8')) > MAX_RECORD_BYTES:
            logger.warning('guard shadow record too large; skipped')
            return
        path = Path(os.environ[ENV_LOG])
        with path.open('a', encoding='utf-8') as stream:
            stream.write(line + '\n')
    except Exception:
        logger.warning('guard shadow record failed; original decision unaffected', exc_info=True)
