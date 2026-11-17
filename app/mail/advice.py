"""评分模块“开发建议”的规范化、五段渲染与版本/冲突判定。

只消费评分模块已有的 next_step 结构；不调用模型、不重新评分、不生成或发送邮件。
“评分结果版本”是可定位一次具体结果的标识；评级/规则版本单独保存，不混用。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

RESULT_PREFIX = 'SR-'
DEFAULT_ADVICE_LIMIT = 4000
DEFAULT_VERSION_LIMIT = 200
MAX_ADVICE_BYTES = 200_000
FIELD_TITLES = {'development_advice': '开发建议', 'score_result_version': '评分结果版本'}
PLACEHOLDER = '（本次评分未提供）'


class AdviceError(ValueError):
    """Actionable advice error; text is safe to show to the operator."""


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _text(value, name, *, required=False, max_length=20_000):
    if value is None:
        value = ''
    if not isinstance(value, str):
        raise AdviceError(f'{name}必须是文本，收到的是{type(value).__name__}')
    value = value.strip()
    if required and not value:
        raise AdviceError(f'{name}不能为空；请提供评分模块的真实输出，不要手填占位内容')
    if len(value) > max_length:
        raise AdviceError(f'{name}长度 {len(value)} 超过 {max_length} 字符；未保存，避免截断')
    return value


def _text_list(value, name, *, max_items=200):
    if value is None:
        return []
    if not isinstance(value, list):
        raise AdviceError(f'{name}必须是列表，收到的是{type(value).__name__}')
    if len(value) > max_items:
        raise AdviceError(f'{name}共 {len(value)} 项，超过 {max_items} 项上限；未保存，请先精简')
    result = []
    for index, item in enumerate(value, 1):
        if not isinstance(item, str):
            raise AdviceError(f'{name}第 {index} 项必须是文本')
        if item.strip():
            result.append(item.strip())
    return result


def _timestamp(value, name):
    if value in (None, ''):
        return datetime.now(timezone.utc)
    if not isinstance(value, str):
        raise AdviceError(f'{name}必须是 ISO 8601 文本')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError as error:
        raise AdviceError(f'{name}格式无效：{value}；应使用 ISO 8601，例如 2026-11-17T10:00:00+08:00') from error
    if parsed.tzinfo is None:
        raise AdviceError(f'{name}必须包含时区，避免把不同时区的评分混为同一版本')
    return parsed


def _basis(value):
    if value is None:
        return []
    if not isinstance(value, list):
        raise AdviceError('已有依据（basis）必须是列表')
    if len(value) > 200:
        raise AdviceError(f'已有依据共 {len(value)} 项，超过 200 项上限；未保存，请先精简')
    result = []
    for index, item in enumerate(value, 1):
        if not isinstance(item, dict):
            raise AdviceError(f'已有依据第 {index} 项必须是对象')
        quote = _text(item.get('quote'), f'已有依据第 {index} 项的原文', required=True)
        result.append({
            'field': _text(item.get('field'), f'已有依据第 {index} 项的字段', max_length=100),
            'state': _text(item.get('state'), f'已有依据第 {index} 项的状态', max_length=100),
            'doc_id': _text(item.get('doc_id'), f'已有依据第 {index} 项的来源编号', max_length=100),
            'quote': quote,
            'url': _text(item.get('url'), f'已有依据第 {index} 项的来源网址', max_length=2000),
            'source_kind': _text(item.get('source_kind'), f'已有依据第 {index} 项的来源类型', max_length=100),
        })
    return result


def _hypothesis(value):
    if value is None:
        return {'text': '', 'status': 'unconfirmed'}
    if isinstance(value, dict):
        text = _text(value.get('text'), '合作假设')
        status = _text(value.get('status'), '合作假设状态', max_length=50) or 'unconfirmed'
        return {'text': text, 'status': status}
    if isinstance(value, str):
        return {'text': value.strip(), 'status': 'unconfirmed'}
    raise AdviceError('合作假设必须是对象或文本')


def _action(value):
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise AdviceError('建议动作（suggested_action）必须是对象')
    blocking = value.get('blocking_tasks') or []
    if not isinstance(blocking, list):
        raise AdviceError('建议动作的 blocking_tasks 必须是列表')
    if len(blocking) > 100:
        raise AdviceError('建议动作的 blocking_tasks 超过 100 项；未保存')
    return {
        'code': _text(value.get('code'), '建议动作代码', max_length=100),
        'reason': _text(value.get('reason'), '建议动作理由'),
        'target_functions': _text_list(value.get('target_functions'), '目标职能', max_items=20),
        'blocking_tasks': blocking,
    }


def _sources(basis):
    seen, result = set(), []
    for item in basis:
        key = (item.get('doc_id'), item.get('url'), item.get('quote'))
        if key in seen:
            continue
        seen.add(key)
        result.append({'doc_id': item.get('doc_id'), 'url': item.get('url'),
                       'quote': item.get('quote'), 'field': item.get('field'),
                       'source_kind': item.get('source_kind')})
    return result


def normalize_advice(payload, *, prospect_code=''):
    """Accept the scoring module's real output and return one stored advice record."""
    if not isinstance(payload, dict):
        raise AdviceError('评分结果必须是结构化对象；纯文本不能作为评分结果导入')
    five = ('basis', 'cooperation_hypothesis', 'verification_questions',
            'suggested_action', 'progression_conditions')
    if isinstance(payload.get('next_step'), dict):
        root = payload['next_step']
    elif any(key in payload for key in five):
        root = payload
    else:
        raise AdviceError('未找到评分模块的 next_step 五项结果（已有依据、合作假设、验证问题、'
                          '建议动作、推进条件）；请导出评分模块真实输出后再导入')
    decision = payload.get('decision') if isinstance(payload.get('decision'), dict) else {}
    encoded = json.dumps({'next_step': root, 'decision': decision}, ensure_ascii=False)
    if len(encoded.encode('utf-8')) > MAX_ADVICE_BYTES:
        raise AdviceError(f'评分结果约 {len(encoded.encode("utf-8"))} 字节，超过 '
                          f'{MAX_ADVICE_BYTES} 字节上限；未保存，请先拆分或精简依据')
    rule_version = _text(root.get('version') or payload.get('rule_version'),
                         '建议规则版本（next_step.version）', required=True, max_length=200)
    grading_rule_version = _text(
        payload.get('grading_rule_version') or decision.get('grading_rule_version')
        or decision.get('rule_version'), '评级规则版本', max_length=200)
    generated_at = _timestamp(payload.get('generated_at') or root.get('generated_at'), '评分结果生成时间')
    basis = _basis(root.get('basis'))
    hypothesis = _hypothesis(root.get('cooperation_hypothesis'))
    questions = _text_list(root.get('verification_questions'), '关键验证问题', max_items=50)
    action = _action(root.get('suggested_action'))
    conditions = _text_list(root.get('progression_conditions'), '推进条件', max_items=50)
    if not any((basis, hypothesis['text'], questions, action['code'] or action['reason'], conditions)):
        raise AdviceError('评分结果的五项建议全为空；未保存，请核对评分模块输出是否完整')
    core = {'basis': basis, 'cooperation_hypothesis': hypothesis,
            'verification_questions': questions, 'suggested_action': action,
            'progression_conditions': conditions, 'rule_version': rule_version,
            'grading_rule_version': grading_rule_version}
    fingerprint = hashlib.sha256(canonical(core).encode('utf-8')).hexdigest()
    explicit = payload.get('result_id') or payload.get('score_result_id') or root.get('result_id')
    if explicit not in (None, ''):
        result_id = _text(explicit, '评分结果标识', required=True, max_length=80)
    else:
        stamp = generated_at.astimezone(timezone.utc).strftime('%Y%m%d')
        key = {'prospect_code': prospect_code or '', 'company': payload.get('company') or '', **core}
        # A supplied generation time makes two runs with identical content distinct;
        # without it, the same payload stays idempotent instead of creating new rows.
        if payload.get('generated_at') or root.get('generated_at'):
            key['generated_at'] = generated_at.isoformat()
        digest = hashlib.sha256(canonical(key).encode('utf-8')).hexdigest()[:12]
        result_id = f'{RESULT_PREFIX}{stamp}-{digest}'
    return {'result_id': result_id, 'rule_version': rule_version,
            'grading_rule_version': grading_rule_version,
            'generated_at': generated_at.isoformat(), 'fingerprint': fingerprint,
            'sources': _sources(basis), **core}


def render_development_advice(advice, limit=None):
    """Render the five fixed sections; never truncate basis or sources."""
    basis = advice.get('basis') or []
    hypothesis = advice.get('cooperation_hypothesis') or {}
    questions = advice.get('verification_questions') or []
    action = advice.get('suggested_action') or {}
    conditions = advice.get('progression_conditions') or []
    lines = ['【已有依据】']
    if basis:
        for item in basis:
            label = item.get('field') or '事实'
            source = item.get('url') or item.get('doc_id') or '来源未标注'
            lines.append(f'- {label}：{item.get("quote", "")}（来源：{source}）')
    else:
        lines.append(PLACEHOLDER)
    text = (hypothesis.get('text') or '').strip()
    if text:
        suffix = '' if text.endswith('（尚待验证）') else '（尚待验证）'
        lines.append(f'【合作假设】{text}{suffix}')
    else:
        lines.append(f'【合作假设】{PLACEHOLDER}')
    lines.append('【验证问题】')
    if questions:
        lines.extend(f'{index}. {item}' for index, item in enumerate(questions, 1))
    else:
        lines.append(PLACEHOLDER)
    lines.append('【建议动作与目标职能】')
    action_parts = []
    if action.get('code'):
        action_parts.append(f'动作：{action["code"]}')
    if action.get('reason'):
        action_parts.append(f'理由：{action["reason"]}')
    if action.get('target_functions'):
        action_parts.append('目标职能：' + '、'.join(action['target_functions']))
    lines.extend(action_parts or [PLACEHOLDER])
    lines.append('【推进条件】')
    if conditions:
        lines.extend(f'- {item}' for item in conditions)
    else:
        lines.append(PLACEHOLDER)
    rendered = '\n'.join(lines)
    if limit is not None and len(rendered) > limit:
        raise AdviceError(f'开发建议渲染后 {len(rendered)} 字符，超过配置上限 {limit} 字符；'
                          '未写入，避免静默截断或丢失来源。请核对表格字段真实上限后调整 '
                          'UTIDE_MAIL_CRM_ADVICE_LIMIT，或精简依据后重试。')
    return rendered


def advice_cells(advice, *, advice_limit=DEFAULT_ADVICE_LIMIT,
                 version_limit=DEFAULT_VERSION_LIMIT):
    """Return the two new workbench cells; missing advice means empty cells."""
    if not advice:
        return {}
    result_id = str(advice.get('result_id') or '').strip()
    if not result_id:
        raise AdviceError('评分结果缺少具体结果标识；未写入“评分结果版本”')
    if len(result_id) > version_limit:
        raise AdviceError(f'评分结果版本标识 {len(result_id)} 字符，超过配置上限 {version_limit} 字符；'
                          '未写入，请核对具体评分结果标识')
    return {'development_advice': render_development_advice(advice, limit=advice_limit),
            'score_result_version': result_id}


def plan_advice_import(existing, incoming):
    """Decide whether an imported result is new or an exact duplicate."""
    if not existing:
        return {'state': 'ready', 'result_id': incoming['result_id']}
    if existing.get('fingerprint') == incoming.get('fingerprint'):
        return {'state': 'duplicate', 'result_id': incoming['result_id']}
    raise AdviceError(
        f'同一评分结果标识 {incoming["result_id"]} 已存在不同内容；未覆盖。'
        '请核对是否重复使用了结果标识，或由评分模块生成新的具体结果标识后重试。')


def merge_advice_evidence(previous, evidence):
    """Keep the advice version already frozen on a link; never replace it silently."""
    merged = dict(evidence or {})
    for key in ('advice_result_id', 'advice_version', 'advice_text'):
        if isinstance(previous, dict) and previous.get(key):
            merged[key] = previous[key]
    return merged


def advice_remote_conflicts(last_synced, remote, wanted):
    """Detect human edits in the sheet before overwriting advice cells.

    A non-empty remote value that differs from both our last synced value and the
    new value is treated as a human edit, including rows never synced by us.
    """
    last_synced = last_synced or {}
    conflicts = []
    for name, value in (wanted or {}).items():
        current = (remote or {}).get(name)
        if current in (None, ''):
            continue
        if current == value:
            continue
        if name in last_synced and current == last_synced.get(name):
            continue
        conflicts.append(name)
    return conflicts
