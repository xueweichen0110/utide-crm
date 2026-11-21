"""User-supplied mail workbench contract.

21 confirmed columns remain unchanged. The two 2026-11-17 additions
(开发建议 / 评分结果版本) have no real field IDs yet: they are resolved from
verified sheet metadata and passed as ``extra_fields``; never fabricated here.

Existing text references are display values. Verified link columns use
separate names and remote record identifiers.
"""
from app.mappings.wecom_cells import relation_cell, single_select_cell

MAIL_WORKBENCH_FIELDS = {
    'record_id': ('fmH4ne', '邮件跟进编号'),
    'lead_id': ('ftcpaA', '关联线索编号'),
    'customer_id': ('fO0DoJ', '关联客户编号'),
    'contact': ('fCZyJZ', '关联联系人'),
    'mail_type': ('fel8sj', '邮件类型'),
    'activity': ('frAkCO', '关联销售活动'),
    'company': ('frgvnG', '公司名称'),
    'owner': ('f34FMS', '负责销售'),
    'direction': ('fGxNG1', '往来方向'),
    'sender': ('fZSk98', '实际发信人'),
    'recipients': ('f9nlo0', '收件人'),
    'cc': ('fdQkn8', '抄送'),
    'subject': ('f34yCt', '邮件主题'),
    'body': ('f6aNwU', '邮件正文'),
    'processing_status': ('fs6udm', '邮件处理状态'),
    'occurred_at': ('fNvB5V', '往来时间'),
    'reply_at': ('fygGha', '客户回复时间'),
    'reply_sender': ('fpT51d', '客户回复人'),
    'message_id': ('fnGHwD', 'Message-ID'),
    'delivery_status': ('fR8HOU', '投递状态'),
    'thread_id': ('fsmmus', '邮件线程编号'),
}
# Title-only contract for the two new text columns. Real IDs come from verified
# sheet metadata (UTIDE_MAIL_CRM_EXTRA_FIELD_IDS_JSON) and must match these titles.
MAIL_WORKBENCH_OPTIONAL_FIELDS = {
    'development_advice': '开发建议',
    'score_result_version': '评分结果版本',
}
# Webhook-only display extension. Keep legacy two-column advice configuration
# separate so its existing all-or-nothing validation remains unchanged.
MAIL_WORKBENCH_EXTRA_DISPLAY_FIELDS = {'first_touch_at': '首次触达时间', 'lead_relation': '关联 AI 线索'}
# Confirmed webhook schema, 2026-11-18. The score-version column fPvrR3 is
# still single_select; it must not receive text until its schema is confirmed.
MAIL_WEBHOOK_OPTIONAL_SCHEMA = {
    'development_advice': {'field_id': 'fxDldB', 'type': 'text'},
    'lead_relation': {'field_id': 'ftcpaA', 'type': 'two_way_link_records'},
}
SINGLE_SELECT = frozenset({'mail_type', 'delivery_status'})
SCORE_VERSION_SELECT_FIELD_ID = 'fPvrR3'


def _fields(extra_fields):
    fields = dict(MAIL_WORKBENCH_FIELDS)
    if (extra_fields or {}).get('lead_relation') == fields['lead_id'][0]:
        del fields['lead_id']
    for name, field_id in (extra_fields or {}).items():
        optional_titles = {**MAIL_WORKBENCH_OPTIONAL_FIELDS, **MAIL_WORKBENCH_EXTRA_DISPLAY_FIELDS}
        if name not in optional_titles:
            raise ValueError('未知的可选字段：' + str(name))
        if name in fields:
            raise ValueError('可选字段与既有字段重名：' + str(name))
        if not isinstance(field_id, str) or not field_id.strip():
            raise ValueError('可选字段ID必须是非空文本：' + str(name))
        fields[name] = (field_id, optional_titles[name])
    return fields


def encode_mail_workbench(values, options, extra_fields=None):
    """Encode typed cells; reject unknown fields/options without partial output.

    options must come from verified sheet metadata, not model-generated labels.
    Missing values are omitted, never synthesized or used to clear old cells.
    """
    fields = _fields(extra_fields)
    if set(values) - set(fields):
        raise ValueError('包含未配置的邮件工作台字段：' + '、'.join(sorted(set(values) - set(fields))))
    result = {}
    for name, value in values.items():
        if value is None:
            continue
        field_id, title = fields[name]
        if name == 'lead_relation':
            links = relation_cell(value)
            if links:
                result[field_id] = links
            continue
        if not isinstance(value, str):
            raise ValueError('展示字段须先转换为明确文本：' + name)
        if name in SINGLE_SELECT or (name == 'score_result_version' and field_id == SCORE_VERSION_SELECT_FIELD_ID):
            if not value:
                continue
            if value not in options.get(name, ()):
                raise ValueError('单选选项尚未配置或未核实：' + title)
            result[field_id] = single_select_cell(value)
        else:
            result[field_id] = value
    return result
