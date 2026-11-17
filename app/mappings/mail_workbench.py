"""User-supplied mail workbench contract.

21 confirmed columns remain unchanged. The two 2026-11-17 additions
(开发建议 / 评分结果版本) have no real field IDs yet: they are resolved from
verified sheet metadata and passed as ``extra_fields``; never fabricated here.

Text references are display values, not WeCom relation cells. No API calls here.
"""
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
SINGLE_SELECT = frozenset({'mail_type', 'delivery_status'})


def _fields(extra_fields):
    fields = dict(MAIL_WORKBENCH_FIELDS)
    for name, field_id in (extra_fields or {}).items():
        if name not in MAIL_WORKBENCH_OPTIONAL_FIELDS:
            raise ValueError('未知的可选字段：' + str(name))
        if name in fields:
            raise ValueError('可选字段与既有字段重名：' + str(name))
        if not isinstance(field_id, str) or not field_id.strip():
            raise ValueError('可选字段ID必须是非空文本：' + str(name))
        fields[name] = (field_id, MAIL_WORKBENCH_OPTIONAL_FIELDS[name])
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
        if not isinstance(value, str):
            raise ValueError('展示字段须先转换为明确文本：' + name)
        field_id, title = fields[name]
        if name in SINGLE_SELECT:
            if not value:
                continue
            if value not in options.get(name, ()):
                raise ValueError('单选选项尚未配置或未核实：' + title)
            result[field_id] = [{'text': value}]
        else:
            result[field_id] = value
    return result
