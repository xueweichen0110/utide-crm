"""Generic roster workbook analysis: structure, mapping, linking and destinations.

Deterministic and side-effect free: it never writes, calls a model or executes a
formula. Workbook text is untrusted data, never an instruction. An import plan is
only written by ``app.mail.roster_import`` after the user confirms its preview.

First version scope: a deterministic header dictionary plus explicit human
``mapping_hints``. Unknown business sheets are reported as ``mapping_needed``;
this module does not claim to understand arbitrary tables automatically.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter, OrderedDict

from app.mail.xlsx_reader import column_index, read_workbook

MAX_BYTES = 8 * 1024 * 1024
MAX_UNCOMPRESSED = 64 * 1024 * 1024
MAX_SHEETS = 50
MAX_ROWS = 20000
MAX_CELLS = 300000
MAX_CELL_CHARS = 32767
GENERIC_HEADER = re.compile(r'^(原列|column|col|unnamed|未命名)\s*[0-9]*$', re.I)
PENDING_SUBJECT = re.compile(r'集团|地域|主体待核|待核|待确认|不写主表|候选')
EMAIL_RE = re.compile(r'^[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+$')
CONTROL_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')
BUSINESS_ROLES = ('main', 'contact_detail', 'evidence', 'dedupe', 'raw')
ROLES = BUSINESS_ROLES + ('notes', 'stats', 'unknown')
# Canonical fields that have a real destination column/table in the mail module.
# Anything else mapped is preserved verbatim as extended data, never dropped.
PG_FIELDS = frozenset({
    'company_name', 'company_code',
    'contact_name', 'contact_email', 'contact_phone', 'contact_title', 'contact_linkedin',
    'company_email', 'company_phone', 'company_linkedin',
    'rating', 'old_rating', 'status', 'path', 'next_action', 'grading_version',
    'context_version', 'verification_status', 'dup_flag', 'dup_customer_name',
    'dup_customer_id', 'dup_type', 'dup_reason', 'source_row_ref',
})

# Deterministic field dictionary. Keys are normalized header labels.
HEADER_FIELDS: 'OrderedDict[str, str]' = OrderedDict()


def _header_key(value):
    text = str(value or '').strip()
    return re.sub(r'[\s\u3000_\-—–/\\:：,，;；()（）\[\]【】*#.。"\'“”]+', '', text).casefold()


def _register(field, *labels):
    for label in labels:
        HEADER_FIELDS[_header_key(label)] = field


_register('company_name', '公司名称', '公司', '客户名称', '企业名称', '单位名称',
          'company', 'company name', 'companyname', 'organization', 'organisation', '客户公司')
_register('parent_company_name', '对应主表公司', '主表公司', '对应公司')
_register('company_code', '公司编号', '企业编号', '编号', '公司id', 'company id', 'company code',
          'companyid', 'companycode', '样本ID', '样本编号', 'sample id')
_register('matched_customer_code', '客户编号', '客户id', 'customer id', 'customer code')
_register('legacy_contact', '原表邮箱/电话（未核验）', '原表邮箱（未核验）', '原表邮箱/电话')
_register('email_source', '原表邮箱来源')
_register('source_row_ref', 'dcat行号', '来源行号', '原始行号')
_register('rating', '最新ai线索评级', '当前评级', '最新评级', '评级', '等级', '评分', 'rating', 'grade')
_register('old_rating', '原表旧评级', '原表旧评级（不参与本次）', '旧评级', 'old rating', 'previous rating')
_register('status', '处理状态', '线索状态', '状态', '线索进度', 'status')
_register('path', '评级路径', '评级依据路径', 'grading path', 'path')
_register('next_action', '下一步动作', '建议下一步行动', '下一步', 'next action')
_register('source_ref', '来源文件/行号', '来源文件', '来源记录id', '来源记录', '信息来源', '来源依据',
           '来源文件及行号', 'source ref', 'source record', 'sourceref')
_register('source_name', '来源', '来源渠道', '来源名称', 'source', 'source channel')
_register('grading_version', '分级版本', '评级规则版本', '规则版本', 'grading version', 'rule version')
_register('context_version', '上下文版本', 'context version')
_register('country', '原表国家', '国家', '国家地区', 'country', 'country region')
_register('city', '原表城市/州', '城市', '州', '城市州', 'city', 'state')
_register('category', '原表类别', '类别', '分类', 'category')
_register('website', '原表官网（未核验）', '原表官网', '官网', '网址', 'website', 'url')
_register('contact_name', '联系人姓名', '联系人', '姓名', 'contact', 'contact name', 'contactname',
          'full name', '联络人')
_register('contact_title', '联系人岗位', '岗位', '职位', '职务', 'title', 'job title', 'position')
_register('contact_email', '个人工作邮箱', '邮箱', '电子邮箱', '工作邮箱', 'email', 'e-mail',
           '邮箱（用户提供）', '邮箱（reveal提供）', 'email address')
_register('contact_phone', '个人工作电话', '电话', '手机', 'phone', 'mobile', 'tel')
_register('contact_linkedin', '个人linkedin', 'linkedin', '个人领英')
_register('company_email', '公司通用邮箱', '通用邮箱', 'general email')
_register('company_phone', '公司总机', '总机', 'main phone')
_register('company_linkedin', '公司linkedin')
_register('target_roles', '建议目标职能', '目标岗位', 'target roles')
_register('verification_status', '联系信息核验状态', '核验状态', '核验说明', 'verification status')
_register('dup_flag', '重复标记', '查重命中', '查重结果', '重复/已存在', 'duplicate')
_register('dup_customer_name', '命中客户名称', '命中客户')
_register('dup_customer_id', '命中客户编号', '客户编号命中')
_register('dup_type', '匹配类型', '命中类型')
_register('dup_reason', '判定依据/地域说明', '判定依据', '命中依据')
_register('evidence_url', '关键证据url', '证据url', '来源url', 'source url')
_register('evidence_title', '来源标题', 'source title')
_register('hypothesis', '合作假设')
_register('gaps', '信息缺口')
_register('tasks', '复核任务')
_register('ai_status', 'ai主体状态')
_register('industry_match', '多肽行业匹配')
_register('coop_path', 'utide合作路径匹配')
_register('ai_role', 'ai识别角色')
_register('demand_signal', '需求信号')
_register('peptide_business', '多肽原料业务')
_register('channel_activity', '实际渠道活动')
_register('downstream', '专业下游覆盖')
_register('quality_risk', '质量风险状态')
_register('evidence_sufficiency', '证据充分度')
_register('company_stage', '公司阶段tokens')
_register('duration', '处理耗时秒')
_register('subject_status', '主体及回填状态', '主体状态', '回填状态')
_register('seq', '序号')
_register('roster_company', '名单公司', '名单公司名')
_register('position_tag', '新定位', '定位')
_register('apollo', 'apollo定位')
_register('basis', '来源依据')
_register('evidence_field', '字段', 'field')
_register('evidence_signal', 'ai提取状态/信号', '字段信号', 'signal')
_register('evidence_id', '证据编号', '证据id', 'evidence id')
_register('evidence_quote', '原文引用', '原文', 'quote', 'evidence', '缓存原文（节选）', '缓存原文', '原文节选')
_register('evidence_type', '来源类型', '证据类型', 'source type')
_register('evidence_check', '引用校验', '校验', '证据状态')

KNOWN_FIELDS = frozenset(HEADER_FIELDS.values())


def _header_field(label):
    key = _header_key(label)
    if not key:
        return ''
    if key in HEADER_FIELDS:
        return HEADER_FIELDS[key]
    if '旧评级' in key:
        return 'old_rating'
    if 'linkedin' in key or '领英' in key:
        return 'company_linkedin' if '公司' in key else 'contact_linkedin'
    if '邮箱' in key or 'email' in key or 'e-mail' in key:
        return 'company_email' if ('公司' in key or '通用' in key or 'general' in key) else 'contact_email'
    if '电话' in key or 'phone' in key or 'mobile' in key:
        return 'company_phone' if ('公司' in key or '总机' in key) else 'contact_phone'
    if '来源' in key and any(word in key for word in ('文件', '行号', '记录', '信息', '依据')):
        return 'source_ref'
    if '来源' in key or 'channel' in key:
        return 'source_name'
    if '评级' in key or 'rating' in key:
        return 'rating'
    if '公司' in key and ('名称' in key or key.endswith('名')):
        return 'company_name'
    if '编号' in key or 'code' in key:
        return 'company_code'
    if '姓名' in key or key == 'name':
        return 'contact_name'
    return ''


def _nonempty(cells):
    return {index: cell for index, cell in cells.items()
            if str(cell.get('value') or '').strip() or cell.get('formula')}


def _labels_for(header):
    labels, seen = {}, Counter()
    for index in sorted(header['labels']):
        label = header['labels'][index]
        seen[label] += 1
        labels[index] = label if seen[label] == 1 else f'{label}#{seen[label]}'
    return labels


def _header_candidates(rows):
    result = []
    for order, (number, cells) in enumerate(rows[:30]):
        values = _nonempty(cells)
        if len(values) < 2:
            continue
        labels = {index: str(cell.get('value') or '').strip() for index, cell in values.items()}
        matched = {index: _header_field(label) for index, label in labels.items()
                   if _header_field(label)}
        generic = [label for label in labels.values() if GENERIC_HEADER.match(label)]
        score = len(matched) * 4 + min(len(values), 10) - (10 if generic and not matched else 0)
        result.append({'order': order, 'row': number, 'labels': labels, 'matched': matched,
                       'generic': generic, 'score': score})
    return result


def _pick_header(candidates):
    if not candidates:
        return None
    best = max(candidates, key=lambda item: (item['score'], -item['order']))
    if not best['matched']:
        generic = next((item for item in candidates if len(item['generic']) >= 2), None)
        if not generic:
            return None
        for item in candidates:
            if item['order'] == generic['order'] + 1 and item['matched']:
                item['generic_above'] = True
                return item
        generic['generic_above'] = True
        generic['matched'] = {}
        return generic
    above = next((item for item in candidates
                  if item['order'] == best['order'] - 1 and item['generic'] and not item['matched']),
                 None)
    if above:
        best['generic_above'] = True
    return best


def _sheet_title(rows, candidates=None):
    """Only title rows above the first header-like row count as a page title."""
    limit = candidates[0]['order'] if candidates else min(len(rows), 3)
    for number, cells in rows[:limit]:
        values = [str(cell.get('value') or '').strip() for cell in cells.values()
                  if str(cell.get('value') or '').strip()]
        if values:
            return ' '.join(values)[:200]
    return ''


def _classify(header, title, nonempty_cells):
    fields = set(header['matched'].values()) if header else set()
    labels = header['labels'] if header else {}
    if header and fields:
        # Evidence identity and quotes describe an existing object, even when a
        # company-name column is present. Webpage titles are not lead sources.
        if 'evidence_quote' in fields and ({'evidence_field', 'evidence_title', 'evidence_url'} & fields):
            return 'evidence'
        if 'company_name' in fields and 'rating' in fields:
            return 'main'
        if {'dup_customer_name', 'company_code'} <= fields and 'contact_name' not in fields:
            return 'dedupe'
        if 'evidence_field' in fields and ({'evidence_quote', 'evidence_signal'} & fields):
            return 'evidence'
        if ('contact_name' in fields and ({'contact_email', 'contact_phone'} & fields)
                and 'rating' not in fields
                and ({'company_code', 'parent_company_name', 'roster_company',
                      'subject_status'} & fields)):
            return 'contact_detail'
        if header.get('generic_above'):
            return 'raw'
        if 'company_name' in fields:
            return 'main'
    if re.search(r'说明|用量|备注|readme|note', title, re.I):
        return 'notes'
    if re.search(r'统计|汇总|命中|summary|stats', title, re.I):
        return 'stats'
    if nonempty_cells < 8:
        # Small reference pages are kept as file positions, not business objects.
        return 'notes'
    return 'unknown'


def _column_field_map(header, role):
    """Return (mapping, duplicates). Duplicate headers keep the first column only."""
    mapping, duplicates, seen = {}, {}, {}
    for index in sorted(header['labels']):
        field = header['matched'].get(index) or ''
        if not field:
            continue
        if field in seen:
            duplicates[index] = {'field': field, 'first_index': seen[field],
                                 'first_label': header['labels'].get(seen[field], '')}
            continue
        mapping[index] = field
        seen[field] = index
    if role == 'main' and 'company_name' not in mapping.values():
        candidate = _assumed_company_column(header)
        if candidate is not None:
            mapping[candidate] = 'company_name'
            header.setdefault('assumed', {})[candidate] = (
                '列头未标明公司名称；按该列内容唯一性推断，请核对后确认')
    return mapping, duplicates


def _assumed_company_column(header):
    data = header.get('_data') or []
    best = None
    for index in sorted({index for _, cells in data for index in _nonempty(cells)}):
        if index in header['matched']:
            continue
        values = [str(cells.get(index, {}).get('value') or '').strip() for _, cells in data]
        values = [value for value in values if value]
        if not values or len(values) < max(1, int(len(data) * 0.6)):
            continue
        if any(len(value) > 200 for value in values):
            continue
        unique = len(set(values)) / len(values)
        if unique < 0.8:
            continue
        score = (unique, len(values))
        if best is None or score > best[0]:
            best = (score, index)
    return best[1] if best else None


def _hinted_sheet(sheet, hint):
    """Apply an explicit human mapping instead of guessing."""
    if not isinstance(hint, dict) or set(hint) - {'role', 'header_row', 'columns', 'data_start_row', 'data_end_row'}:
        raise ValueError(f'工作表“{sheet["name"]}”的映射提示字段无效；仅支持 role、header_row、columns、data_start_row、data_end_row')
    role = hint.get('role') or 'main'
    if role not in ROLES:
        raise ValueError(f'工作表“{sheet["name"]}”的映射角色无效；可选：' + '、'.join(ROLES))
    columns = hint.get('columns') or {}
    if not isinstance(columns, dict) or len(columns) > 200:
        raise ValueError(f'工作表“{sheet["name"]}”的列映射必须是对象')
    mapping, seen = {}, set()
    known_columns = {index for _, cells in sheet['rows'] for index in cells}
    for letter, field in columns.items():
        if not isinstance(letter, str) or not re.fullmatch(r'[A-Z]{1,3}', letter.strip()):
            raise ValueError(f'工作表“{sheet["name"]}”的列映射使用了无效列标：{letter}')
        if field not in KNOWN_FIELDS:
            raise ValueError(f'工作表“{sheet["name"]}”的列映射包含未知字段：{field}')
        index = column_index(letter.strip())
        if index not in known_columns:
            raise ValueError(f'工作表“{sheet["name"]}”中不存在列 {letter}；请核对列标')
        if field in seen and field == 'company_name':
            raise ValueError(f'工作表“{sheet["name"]}”把多个列映射为公司名称；请只保留一列')
        seen.add(field)
        mapping[index] = field
    header_row = hint.get('header_row')
    header = None
    if header_row not in (None, 0):
        if type(header_row) is not int or header_row < 0:
            raise ValueError(f'工作表“{sheet["name"]}”的表头行号必须是整数，0 表示无表头')
        for number, cells in sheet['rows']:
            if number == header_row:
                header = {'order': 0, 'row': number, 'generic': [], 'score': 0,
                          'labels': {index: str(cell.get('value') or '').strip()
                                     for index, cell in cells.items()}, 'matched': {}}
                break
        if header is None:
            raise ValueError(f'工作表“{sheet["name"]}”中不存在第 {header_row} 行表头')
    if header is None:
        header = {'order': 0, 'row': None, 'labels': {}, 'matched': {}, 'generic': [], 'score': 0}
    header['hinted'] = True
    start, end = hint.get('data_start_row'), hint.get('data_end_row')
    for key, value in (('data_start_row', start), ('data_end_row', end)):
        if value is not None and (type(value) is not int or value < 1):
            raise ValueError(f'工作表“{sheet["name"]}”的 {key} 必须为正整数')
    if start is not None and header_row and start <= header_row:
        raise ValueError('数据起始行必须在表头之后')
    if start is not None and end is not None and end < start:
        raise ValueError('数据结束行不能早于起始行')
    header['data_start_row'], header['data_end_row'] = start, end
    return role, header, mapping


def _extended_cells(header, mapping, duplicates, cells, kind):
    """Every non-empty cell without a PG destination is preserved with its origin.

    Cells mapped to a field that has no column in the mail module stay here with
    their canonical field name, original header, value and sheet position.
    """
    labels = _labels_for(header)
    result = []
    for index in sorted(cells):
        cell = cells[index]
        value = str(cell.get('value') or '').strip()
        link = cell.get('hyperlink') or ''
        formula = cell.get('formula') or ''
        if not value and not link and not formula:
            continue
        field = mapping.get(index) or ''
        if field in PG_FIELDS and index not in duplicates:
            continue
        label = labels.get(index) or f'列{index + 1}'
        status, note = 'extended', ''
        if field:
            note = '原列保留（暂无独立字段列），已按字段名保存'
        if index in duplicates:
            duplicate = duplicates[index]
            status = 'needs_review'
            note = (f'与“{duplicate["first_label"]}”列重复；已按位置保留，'
                    '未覆盖已有列值，请核对')
        if formula:
            status = 'needs_review'
            note = '公式未执行；保留缓存值（可能过期）：' + formula
        if link:
            if value:
                note = (note + '；' if note else '') + '另有超链接目标，已保留'
            else:
                value = link
                note = (note + '；' if note else '') + '单元格无显示文本，保留超链接目标'
        result.append({'column_index': index, 'column_letter': cell.get('column') or '',
                       'column_name': label, 'field': field, 'value': value,
                       'kind': kind, 'status': status, 'link': link if value else '',
                       'note': note, 'type': cell.get('type') or 'string'})
    return result


def _email_list(value):
    parts = [item.strip() for item in re.split(r'[;；,，\n]+', str(value or '')) if item.strip()]
    if not parts:
        return []
    valid = [item for item in parts if EMAIL_RE.fullmatch(item)]
    return valid if len(valid) == len(parts) else []


def _contact_from(fields, note):
    name = str(fields.get('contact_name') or '').strip()
    title = str(fields.get('contact_title') or '').strip()
    phone = str(fields.get('contact_phone') or '').strip()
    linkedin = str(fields.get('contact_linkedin') or '').strip()
    raw_email = str(fields.get('contact_email') or '').strip()
    emails = _email_list(raw_email) or ([raw_email] if raw_email and '@' in raw_email else [])
    contacts, warnings = [], []
    if raw_email and not emails:
        warnings.append(f'邮箱格式无法自动拆分：{raw_email}；已保留原值待核对')
    if not emails:
        if name:
            contacts.append({'name': name, 'email': '', 'title': title, 'role': '',
                             'phone': phone, 'verified': False,
                             'evidence': {'linkedin': linkedin, 'note': note}})
        elif title or phone:
            warnings.append('有联系人岗位或电话但缺少姓名与邮箱；已保留原值，未创建占位联系人')
    for email in emails:
        contacts.append({'name': name, 'email': email.casefold(), 'title': title, 'role': '',
                         'phone': phone, 'verified': False,
                         'evidence': {'linkedin': linkedin, 'note': note}})
    return contacts, warnings


def _row_values(mapping, cells):
    return {field: str(cells.get(index, {}).get('value') or '').strip()
            for index, field in mapping.items()}


def _main_row(header, mapping, duplicates, number, cells, options):
    fields = _row_values(mapping, cells)
    labels = _labels_for(header)
    warnings = []
    row = {'sheet': options['sheet'], 'row': number, 'kind': 'main',
           'external_code': fields.get('company_code') or '',
           'company_name': fields.get('company_name') or '',
           'contacts': [], 'sources': [], 'score_snapshot': {}, 'attributes': [],
           'warnings': warnings, 'state': 'ready', 'error': '',
           'code_scope': options['code_scope']}
    if not row['company_name']:
        row.update(state='failed', error='缺少公司名称，无法确定待触达主体；本行未导入')
    contacts, contact_warnings = _contact_from(fields, options['origin'])
    warnings.extend(contact_warnings)
    row['contacts'] = contacts
    company_email = str(fields.get('company_email') or '').strip()
    if company_email:
        emails = _email_list(company_email)
        if emails:
            for email in emails:
                if all(item['email'] != email.casefold() for item in row['contacts']):
                    row['contacts'].append({'name': '', 'email': email.casefold(), 'title': '',
                                            'role': '公司通用邮箱', 'phone': '', 'verified': False,
                                            'evidence': {'note': '来自公司通用邮箱列；非个人联系人'}})
        else:
            warnings.append(f'公司通用邮箱格式无效：{company_email}；已保留原值待核对')
    snapshot = {}
    for field in ('rating', 'old_rating', 'status', 'path', 'next_action',
                  'grading_version', 'context_version'):
        if fields.get(field):
            snapshot[field] = fields[field]
    for field in ('verification_status', 'dup_flag', 'dup_customer_name', 'dup_customer_id',
                  'dup_type', 'dup_reason'):
        if fields.get(field):
            snapshot[field] = fields[field]
    if fields.get('source_row_ref'):
        snapshot['source_row_ref'] = fields['source_row_ref']
    row['score_snapshot'] = snapshot
    source_name = str(fields.get('source_name') or options.get('source_name') or '').strip()
    source_ref = fields.get('source_ref') or ''
    base_ref = options['origin']
    if source_ref and source_ref not in base_ref:
        base_ref = f'{base_ref}（来源标注：{source_ref}）'
    row['sources'] = ([{'source_id': source_name, 'source_name': source_name,
                        'source_ref': base_ref, 'import_batch_id': ''}]
                      if source_name else [])
    row['source_ref'] = base_ref
    row['fields'] = {field: value for field, value in fields.items() if value}
    row['attributes'] = _extended_cells(header, mapping, duplicates, cells, 'main')
    row['linked_details'] = []
    return row


def _detail_row(header, mapping, duplicates, number, cells, options, role):
    fields = _row_values(mapping, cells)
    company_name = (fields.get('parent_company_name') or fields.get('roster_company')
                    or fields.get('company_name') or '')
    row = {'sheet': options['sheet'], 'row': number, 'kind': role,
           'external_code': fields.get('company_code') or '',
           'company_name': company_name,
           'match': '', 'target_external_code': '', 'target_company': '',
           'warnings': [], 'contact': None, 'candidate': None, 'dedupe': None,
           'fields': {field: value for field, value in fields.items() if value},
           'attributes': _extended_cells(header, mapping, duplicates, cells, role),
           'subject_pending': False}
    subject = fields.get('subject_status') or ''
    row['subject_pending'] = bool(subject and PENDING_SUBJECT.search(subject))
    if role == 'contact_detail':
        contacts, warnings = _contact_from(fields, options['origin'])
        row['warnings'].extend(warnings)
        row['contact'] = contacts[0] if contacts else None
        if row['contact'] and fields.get('position_tag'):
            row['contact']['role'] = fields['position_tag']
        if row['subject_pending']:
            row['candidate'] = {'company_name': fields.get('roster_company') or row['company_name'],
                                'contact': row['contact'], 'subject_status': subject}
            row['contact'] = None
    elif role == 'dedupe':
        row['dedupe'] = {key: fields[key] for key in
                         ('dup_flag', 'dup_customer_name', 'dup_customer_id', 'dup_type',
                          'dup_reason') if fields.get(key)}
    if role != 'raw' and not row['external_code'] and not row['company_name']:
        row['warnings'].append('缺少公司编号与公司名称，无法关联主表；已保留原值待核对')
    return row


def _merge_contacts(target, contacts, origin, warnings):
    existing = {item['email'] or ('name:' + str(item.get('name') or '').casefold())
                for item in target['contacts']}
    for contact in contacts:
        key = contact['email'] or ('name:' + str(contact.get('name') or '').casefold())
        if key not in existing:
            target['contacts'].append(contact)
            existing.add(key)
            continue
        if not contact['email']:
            continue
        same = next((item for item in target['contacts'] if item['email'] == contact['email']), None)
        if same and same.get('name') and contact.get('name') and same['name'] != contact['name']:
            warnings.append(f'{origin}：邮箱与已有联系人相同但姓名不同；未覆盖主表联系人')
            target['attributes'].extend([
                {'column_index': 0, 'column_letter': '', 'column_name': '明细联系人姓名',
                 'value': contact['name'], 'kind': 'contact_detail', 'status': 'needs_review',
                 'link': '', 'note': '与主表同邮箱联系人姓名不同', 'type': 'string'},
                {'column_index': 0, 'column_letter': '', 'column_name': '明细联系人岗位',
                 'value': contact.get('title') or '', 'kind': 'contact_detail',
                 'status': 'needs_review', 'link': '', 'note': '未覆盖主表联系人',
                 'type': 'string'}])


def _cell_counts(cells, mapping, extended, duplicates):
    nonempty = len(_nonempty(cells))
    structured = sum(1 for index, field in mapping.items()
                     if field in PG_FIELDS and index not in duplicates
                     and str(cells.get(index, {}).get('value') or '').strip())
    return {'nonempty': nonempty, 'structured': structured, 'extended': len(extended)}


def _same_name_groups(rows):
    groups = {}
    for row in rows:
        if not row['company_name']:
            continue
        groups.setdefault(_header_key(row['company_name']), []).append(row)
    return {key: items for key, items in groups.items() if len(items) > 1}


def _merge_same_name(rows, policy):
    groups = _same_name_groups(rows)
    conflicts = []
    for key, items in groups.items():
        conflicts.append({'type': 'same_name_in_file', 'company_name': items[0]['company_name'],
                          'rows': [{'sheet': row['sheet'], 'row': row['row'],
                                    'external_code': row['external_code']} for row in items],
                          'message': '同一文件内归一化公司名称相同；名称相同仍可能是不同主体，'
                                     '请选择合并或逐行核对主体后再导入'})
        if policy == 'merge':
            primary = items[0]
            for other in items[1:]:
                _merge_contacts(primary, other['contacts'], f'{other["sheet"]}/第{other["row"]}行',
                                primary['warnings'])
                primary['attributes'].extend(other['attributes'])
                for field, value in other['score_snapshot'].items():
                    if field not in primary['score_snapshot']:
                        primary['score_snapshot'][field] = value
                    elif primary['score_snapshot'][field] != value:
                        primary['warnings'].append(
                            f'{field} 在同一文件同名行中不一致：保留 {primary["score_snapshot"][field]}，'
                            f'另有 {value}（{other["sheet"]}/第{other["row"]}行）')
                if other['external_code'] and primary['external_code'] and \
                        other['external_code'] != primary['external_code']:
                    primary['warnings'].append(
                        f'同名行编号不同：{primary["external_code"]} / {other["external_code"]}；'
                        '仅按名称合并，请核对主体')
                other.update(state='skipped', error=f'已按名称合并到本文件第 {primary["row"]} 行',
                             merged_into_row=primary['row'], merged_into_sheet=primary['sheet'])
        elif policy == 'hold':
            for row in items:
                row.update(state='failed',
                           error='同一文件内公司名称重复；按当前设置保留待核对，未导入')
    return conflicts


def _validation(rows, details, workbook, duplicates):
    snapshot_fields = Counter()
    missing_code = 0
    invalid_emails = []
    duplicate_emails = []
    for row in rows:
        snapshot_fields.update(row['score_snapshot'].keys())
        if not row['external_code']:
            missing_code += 1
        emails = [item['email'] for item in row['contacts'] if item['email']]
        for contact in row['contacts']:
            if contact['email'] and not EMAIL_RE.fullmatch(contact['email']):
                invalid_emails.append({'sheet': row['sheet'], 'row': row['row'],
                                       'email': contact['email']})
        if len(emails) != len(set(emails)):
            duplicate_emails.append({'sheet': row['sheet'], 'row': row['row']})
    long_values = [{'sheet': row['sheet'], 'row': row['row'], 'column': attribute['column_name']}
                   for row in rows for attribute in row['attributes']
                   if len(attribute['value']) > 1000]
    return {
        'company_name_rows': sum(1 for row in rows if row['company_name']),
        'company_name_missing': sum(1 for row in rows if not row['company_name']),
        'external_code_rows': sum(1 for row in rows if row['external_code']),
        'external_code_missing': missing_code,
        'invalid_emails': invalid_emails[:50],
        'duplicate_emails': duplicate_emails[:50],
        'score_snapshot_fields': dict(sorted(snapshot_fields.items())),
        'duplicate_headers': [{'sheet': sheet, 'column': duplicate['first_label'],
                               'field': duplicate['field']}
                              for sheet, items in duplicates.items() for duplicate in items],
        'formula_cells': workbook['formula_cells'][:50],
        'formula_total': len(workbook['formula_cells']),
        'hyperlink_total': len(workbook['hyperlink_cells']),
        'long_values': long_values[:50],
        'long_value_total': len(long_values),
    }


def _destinations(structure, rows, details, ignored, workbook):
    structured, extended, needs_review = Counter(), Counter(), []
    business_cells = structured_cells = extended_cells = 0
    for item in structure:
        counts = item.pop('_counts', None)
        if item['role'] in BUSINESS_ROLES and counts:
            business_cells += counts['nonempty']
            structured_cells += counts['structured']
            extended_cells += counts['extended']
    for row in rows:
        for field in row['score_snapshot']:
            structured[field] += 1
        if row.get('company_name'):
            structured['company_name'] += 1
        if row.get('external_code'):
            structured['company_code'] += 1
        structured['contacts'] += len(row['contacts'])
        structured['sources'] += len(row['sources'])
        for attribute in row['attributes']:
            key = (attribute['column_name'], row['sheet'])
            if attribute['status'] == 'extended':
                extended[key] += 1
            else:
                needs_review.append({'sheet': row['sheet'], 'row': row['row'],
                                     'column': attribute['column_name'],
                                     'reason': attribute['note'] or '需核对'})
    for row in details:
        for attribute in row['attributes']:
            key = (attribute['column_name'], row['sheet'])
            if attribute['status'] == 'extended':
                extended[key] += 1
            else:
                needs_review.append({'sheet': row['sheet'], 'row': row['row'],
                                     'column': attribute['column_name'],
                                     'reason': attribute['note'] or '需核对'})
    unassigned = max(0, business_cells - structured_cells - extended_cells)
    return {
        'structured': [{'field': key, 'count': value} for key, value in sorted(structured.items())],
        'extended': [{'sheet': sheet, 'header': header, 'count': count}
                     for (header, sheet), count in sorted(extended.items(),
                                                          key=lambda item: (-item[1], item[0]))],
        'needs_review': needs_review[:200],
        'needs_review_total': len(needs_review),
        'ignored': ignored,
        'business_cells': business_cells,
        'structured_cells': structured_cells,
        'extended_cells': extended_cells,
        'unassigned_business_cells': unassigned,
        'formula_cells': len(workbook['formula_cells']),
        'hyperlink_cells': len(workbook['hyperlink_cells']),
        'untouched_preserved': extended_cells,
    }


def analyze(content, filename, options=None):
    """Parse a workbook and build a write plan without touching the database."""
    options = dict(options or {})
    filename = str(filename or '')[:200]
    options.setdefault('filename', filename)
    options.setdefault('source_name', '')
    options.setdefault('same_name_policy', '')
    hints = options.get('mapping_hints') or {}
    if not isinstance(hints, dict) or len(hints) > MAX_SHEETS:
        raise ValueError('映射提示必须是“工作表名→{role,header_row,columns}”的对象')
    workbook = read_workbook(content, filename, allow_formulas=True,
                             max_bytes=MAX_BYTES, max_uncompressed=MAX_UNCOMPRESSED,
                             max_sheets=MAX_SHEETS, max_rows=MAX_ROWS,
                             max_cells=MAX_CELLS, max_cell_chars=MAX_CELL_CHARS)
    file_sha256 = hashlib.sha256(content).hexdigest()
    code_scope = 'file:' + file_sha256[:16]
    sheet_names = {item['name'] for item in workbook['sheets']}
    unknown_hints = set(hints) - sheet_names
    if unknown_hints:
        raise ValueError('映射提示中的工作表不存在：' + '、'.join(sorted(unknown_hints)))
    structure, details, rows, ignored, mapping_needed = [], [], [], [], []
    duplicates_by_sheet = {}
    for sheet in workbook['sheets']:
        hint = hints.get(sheet['name'])
        candidates = _header_candidates(sheet['rows'])
        title = _sheet_title(sheet['rows'], candidates)
        if hint is not None:
            role, header, mapping = _hinted_sheet(sheet, hint)
            duplicates = {}
        else:
            header = _pick_header(candidates)
            role = _classify(header, title,
                             sum(len(_nonempty(cells)) for _, cells in sheet['rows']))
            mapping, duplicates = ({}, {})
        data = []
        if header and header.get('row'):
            data = [(number, cells) for number, cells in sheet['rows'] if number > header['row']]
        elif header and header.get('hinted') and header.get('row') is None:
            data = list(sheet['rows'])
        header = header or {}
        if header.get('hinted') and (header.get('data_start_row') is not None or header.get('data_end_row') is not None):
            selected = []
            for number, cells in data:
                if ((header.get('data_start_row') is not None and number < header['data_start_row']) or
                        (header.get('data_end_row') is not None and number > header['data_end_row'])):
                    ignored.append({'sheet': sheet['name'], 'row': number,
                                    'cells': len(_nonempty(cells)),
                                    'reason': '模型映射指定的数据范围外；原值保留供确认',
                                    'preserved_cells': cells})
                else:
                    selected.append((number, cells))
            data = selected
        if header.get('labels'):
            filtered = []
            for number, cells in data:
                values = _nonempty(cells)
                if len(values) >= 2 and all(
                        index in header['labels'] and
                        _header_key(cell.get('value')) == _header_key(header['labels'][index])
                        for index, cell in values.items()):
                    ignored.append({'sheet': sheet['name'], 'row': number,
                                    'cells': len(values),
                                    'reason': '重复表头；原文件保留，不创建业务对象'})
                else:
                    filtered.append((number, cells))
            data = filtered
        header['_data'] = data
        if hint is None and header.get('matched'):
            mapping, duplicates = _column_field_map(header, role)
        elif hint is None:
            mapping, duplicates = {}, {}
        duplicates_by_sheet[sheet['name']] = ([] if role == 'raw'
                                              else list(duplicates.values()))
        labels = _labels_for(header) if header.get('labels') else {}
        entry = {'name': sheet['name'], 'role': role,
                 'row_count': len(sheet['rows']),
                 'column_count': len({index for _, cells in sheet['rows'] for index in cells}),
                 'header_row': header.get('row'), 'headers': [],
                 'mapping': [], 'assumed': header.get('assumed') or {},
                 'data_start_row': header.get('data_start_row'),
                 'data_end_row': header.get('data_end_row'),
                 'reason': '', 'cells': {}, 'title': title[:200]}
        entry['headers'] = [labels[index] for index in sorted(labels)]
        entry['mapping'] = [{'column_index': index,
                             'column': workbook_column(index),
                             'header': labels.get(index, ''),
                             'field': field} for index, field in sorted(mapping.items())]
        if role == 'main':
            options_for_sheet = {**options, 'sheet': sheet['name'], 'code_scope': code_scope,
                                 'origin': f'{filename}/{sheet["name"]}/第{{row}}行'}
            for number, cells in data:
                origin = f'{filename}/{sheet["name"]}/第{number}行'
                row = _main_row(header, mapping, duplicates, number, cells,
                                {**options_for_sheet, 'origin': origin})
                row['_counts'] = _cell_counts(cells, mapping, row['attributes'], duplicates)
                rows.append(row)
            entry['_counts'] = {key: sum(row['_counts'][key] for row in rows
                                         if row['sheet'] == sheet['name'])
                                for key in ('nonempty', 'structured', 'extended')}
            if not any(field == 'company_name' for field in mapping.values()):
                mapping_needed.append({'sheet': sheet['name'],
                                       'reason': '未找到可靠的公司名称列；请提供列映射',
                                       'headers': entry['headers']})
        elif role in ('contact_detail', 'evidence', 'dedupe', 'raw'):
            raw_mapping = {} if role == 'raw' else mapping
            options_for_sheet = {**options, 'sheet': sheet['name'], 'code_scope': code_scope,
                                 'origin': f'{filename}/{sheet["name"]}/第{{row}}行'}
            for number, cells in data:
                origin = f'{filename}/{sheet["name"]}/第{number}行'
                row = _detail_row(header, raw_mapping, {} if role == 'raw' else duplicates,
                                  number, cells, {**options_for_sheet, 'origin': origin}, role)
                row['_counts'] = _cell_counts(cells, raw_mapping, row['attributes'],
                                              {} if role == 'raw' else duplicates)
                details.append(row)
            entry['_counts'] = {key: sum(row['_counts'][key] for row in details
                                         if row['sheet'] == sheet['name'])
                                for key in ('nonempty', 'structured', 'extended')}
        elif role in ('notes', 'stats'):
            cells = sum(len(_nonempty(cell)) for _, cell in sheet['rows'])
            ignored.append({'sheet': sheet['name'], 'cells': cells,
                            'reason': '说明/统计页不创建业务对象；保留文件定位'})
            entry['reason'] = '说明/统计页仅保留定位，不创建业务对象'
            entry['_counts'] = {'nonempty': cells, 'structured': 0, 'extended': 0}
        else:
            cells = sum(len(_nonempty(cell)) for _, cell in sheet['rows'])
            entry['reason'] = '未能可靠识别表头或业务用途；未创建业务对象'
            entry['_counts'] = {'nonempty': cells, 'structured': 0, 'extended': 0}
            mapping_needed.append({'sheet': sheet['name'],
                                   'reason': '未能可靠识别表头或业务用途；请提供表头行与列映射',
                                   'headers': entry['headers']})
        structure.append(entry)

    if not rows:
        raise ValueError('未识别到包含公司名称的主表；请提供 mapping_hints（表头行与列映射）后重试')

    conflicts = _merge_same_name(rows, options.get('same_name_policy') or '')

    for row in rows:
        row['entity_key'] = (f'{code_scope}:code:{row["external_code"].casefold()}'
                             if row['external_code']
                             else f'{code_scope}:name:{_header_key(row["company_name"])}')
    main_by_code, main_by_name = {}, {}
    for row in rows:
        if row['external_code']:
            main_by_code.setdefault(row['external_code'].casefold(), []).append(row)
        if row['company_name']:
            main_by_name.setdefault(_header_key(row['company_name']), []).append(row)

    unlinked, candidates = [], []
    for row in details:
        if row['kind'] == 'raw':
            continue
        target, match = None, ''
        code = (row.get('external_code') or '').casefold()
        if code and code in main_by_code:
            matches = main_by_code[code]
            if len(matches) == 1:
                target, match = matches[0], 'code'
            else:
                row['warnings'].append('同一文件编号对应多行主表，未自动关联')
        if target is None:
            name_key = _header_key(row.get('company_name') or '')
            matches = main_by_name.get(name_key) or []
            if len(matches) == 1:
                row['match'] = 'name_candidate'
                candidates.append({'sheet': row['sheet'], 'row': row['row'], 'kind': row['kind'],
                                   'company_name': row['company_name'],
                                   'candidate_company': matches[0]['company_name'],
                                   'candidate_row': matches[0]['row'],
                                   'reason': '仅公司名称候选匹配；未自动挂接联系人或证据，请人工确认主体',
                                   'contact': row.get('contact'),
                                   'attributes': row['attributes']})
                unlinked.append(candidates[-1])
                continue
            if len(matches) > 1:
                row['warnings'].append('公司名称对应多行主表，未自动关联')
        row['match'] = match or 'none'
        if target is None:
            unlinked.append({'sheet': row['sheet'], 'row': row['row'], 'kind': row['kind'],
                             'reason': '缺少可用的文件内编号，未自动关联；原值保留待核对',
                             'contact': row.get('contact'), 'attributes': row['attributes']})
            continue
        row['target_external_code'] = target['external_code']
        row['target_company'] = target['company_name']
        row['target_entity_key'] = target.get('entity_key') or ''
        if row['kind'] == 'contact_detail':
            if row.get('contact'):
                _merge_contacts(target, [row['contact']], f'{row["sheet"]}/第{row["row"]}行',
                                target['warnings'])
            elif row.get('candidate'):
                candidate = {'company_name': row['candidate']['company_name'],
                             'contact': row['candidate']['contact'],
                             'subject_status': row['candidate']['subject_status'],
                             'source': {'sheet': row['sheet'], 'row': row['row']}}
                target.setdefault('candidates', []).append(candidate)
                target['attributes'].extend([
                    {'column_index': 0, 'column_letter': '', 'column_name': '候选联系人姓名',
                     'value': (candidate['contact'] or {}).get('name') or '',
                     'kind': 'contact_candidate', 'status': 'needs_review', 'link': '',
                     'note': '集团/地域主体待核，未自动确认为本公司联系人', 'type': 'string'},
                    {'column_index': 0, 'column_letter': '', 'column_name': '候选联系人邮箱',
                     'value': (candidate['contact'] or {}).get('email') or '',
                     'kind': 'contact_candidate', 'status': 'needs_review', 'link': '',
                     'note': '集团/地域主体待核，未自动确认为本公司联系人', 'type': 'string'},
                    {'column_index': 0, 'column_letter': '', 'column_name': '主体及回填状态',
                     'value': candidate['subject_status'] or '',
                     'kind': 'contact_candidate', 'status': 'needs_review', 'link': '',
                     'note': '主体待核；不自动确认归属', 'type': 'string'}])
            target['attributes'].extend(row['attributes'])
        elif row['kind'] == 'dedupe':
            dedupe = row.get('dedupe') or {}
            if dedupe:
                snapshot = target['score_snapshot']
                if 'historical_dedup' in snapshot:
                    row['warnings'].append('主表已有查重命中记录；本行未覆盖')
                else:
                    snapshot['historical_dedup'] = dedupe
                    snapshot['historical_dedup_note'] = (
                        '历史查重命中仅作来源记录，不证明当前CRM关联、访问权限或联系人有效性')
            target['attributes'].extend(row['attributes'])
        else:
            target['attributes'].extend(row['attributes'])
        target['linked_details'].append({
            'kind': row['kind'], 'sheet': row['sheet'], 'row': row['row'],
            'match': row['match'], 'fields': row['fields'], 'cells': row['attributes'],
            'origin': f'{filename}/{row["sheet"]}/第{row["row"]}行'})

    for row in rows:
        if row['state'] == 'failed':
            continue
        if any('格式' in warning or '未创建占位联系人' in warning or '未覆盖' in warning
               or '不一致' in warning or '编号不同' in warning for warning in row['warnings']):
            row['state'] = 'needs_review'
        if any(attribute['status'] == 'needs_review' for attribute in row['attributes']):
            row['state'] = 'needs_review'

    destinations = _destinations(structure, rows, details, ignored, workbook)
    for item in structure:
        item.pop('_counts', None)
    for row in rows:
        row.pop('_counts', None)
    for row in details:
        row.pop('_counts', None)
    validation = _validation(rows, details, workbook,
                             {sheet: items for sheet, items in duplicates_by_sheet.items() if items})
    associations = {
        'code_linked': sum(1 for row in details if row['match'] == 'code'),
        'name_candidate': sum(1 for row in details if row['match'] == 'name_candidate'),
        'unlinked': sum(1 for row in details if row['match'] == 'none'),
        'subject_candidates': sum(len(row.get('candidates') or []) for row in rows),
        'raw_records': sum(1 for row in details if row['kind'] == 'raw'),
    }
    unsupported = [{'sheet': name, 'reason': '含嵌入图片/对象，未提取；原文件定位保留'}
                   for name in workbook['media']][:20]
    return {'file_sha256': file_sha256, 'filename': filename,
            'structure': structure, 'mapping': [
                {'sheet': item['name'], 'header_row': item['header_row'],
                 'columns': item['mapping'], 'assumed': item['assumed']}
                for item in structure if item['mapping']],
            'sheet_overview': [{'name': item['name'], 'role': item['role'],
                                'row_count': item['row_count'],
                                'column_count': item['column_count']}
                               for item in structure],
            'rows': rows, 'details': details, 'unlinked': unlinked,
            'candidates': candidates, 'ignored': ignored,
            'unknown_sheets': [item['sheet'] for item in mapping_needed],
            'mapping_needed': mapping_needed,
            'conflicts': conflicts, 'destinations': destinations,
            'validation': validation, 'associations': associations,
            'media': workbook['media'], 'unsupported': unsupported,
            'unlinked_count': len(unlinked),
            # Coverage of every non-empty business cell, not a claim that every
            # value is correct. Review items are reported separately.
            'complete': (not mapping_needed
                         and destinations['unassigned_business_cells'] == 0),
            'review_required': bool(destinations['needs_review_total']
                                    or workbook['formula_cells'])}


def workbook_column(index):
    letters = ''
    while index > 0:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def preview_summary(analysis, existing=None):
    """Counts, conflicts and limits shown before the confirmation token is issued."""
    existing = existing or {}
    rows = analysis['rows']
    counts = Counter(row['state'] for row in rows)
    reuse, new, skipped = [], [], []
    for row in rows:
        if row['state'] in ('failed', 'skipped'):
            skipped.append(row)
            continue
        code = existing.get(_header_key(row.get('company_name')))
        if code:
            row['existing_prospect_code'] = code
            row['disposition'] = 'reuse_candidate'
            # A normalized name is only a candidate: the human confirms reuse in
            # the preview, and the existing object's sources stay visible.
            row['reuse_basis'] = 'normalized_name'
            reuse.append(row)
        else:
            row['disposition'] = 'create'
            new.append(row)
    contacts_total = sum(len(row.get('contacts') or []) for row in rows
                         if row['state'] not in ('failed', 'skipped'))
    candidates_total = sum(len(row.get('candidates') or []) for row in rows)
    destinations = analysis['destinations']
    return {
        'sheets': analysis['structure'],
        'rows_total': len(rows),
        'rows_ready': counts.get('ready', 0),
        'rows_needs_review': counts.get('needs_review', 0),
        'rows_failed': counts.get('failed', 0),
        'rows_skipped': counts.get('skipped', 0),
        'objects_new': len(new),
        'objects_reuse': len(reuse),
        'contacts_total': contacts_total,
        'candidate_contacts': candidates_total,
        'unlinked_details': analysis['unlinked_count'],
        'conflicts': analysis['conflicts'],
        'mapping': analysis['mapping'],
        'mapping_needed': analysis['mapping_needed'],
        'destinations': destinations,
        'validation': analysis['validation'],
        'associations': analysis['associations'],
        'unsupported': analysis['unsupported'],
        'unknown_sheets': analysis['unknown_sheets'],
        'complete': analysis['complete'],
        'review_required': analysis['review_required'],
        'crm_writes': False,
        'email_sends': False,
        'smart_sheet_direct_writes': False,
        'note': ('本预览不写入CRM客户/联系人/线索/销售活动/商机，不生成、保存或发送邮件，'
                 '不直接写智能表格；确认后仅写入邮件模块待触达表，由既有同步任务投影23列。'),
    }
