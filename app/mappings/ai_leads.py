"""New AI-lead target. Does not change the legacy screening table mapping."""
import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from app.mappings.wecom_cells import relation_cell, single_select_cell

SCHEMA=json.loads(Path(__file__).with_name('ai_leads_schema_20261119.json').read_text(encoding='utf-8'))['schema']
FIELDS={
 'screening_id':'f3eogv','market_intelligence_code':'f9C68T','company_name':'f6LW6x','source':'f4RfSY',
 'ai_screening_status':'fdNPZj','screened_at':'fbnzHO','prompt_version':'fInNI7','model_name':'fZXFKn',
 'ai_customer_type':'fYKDpX','ai_qualification':'f3XMnB','ai_exact_product_match':'faFyWT',
 'ai_related_opportunity':'fdAzaf','ai_external_sourcing':'fKIGiT','ai_demand_evidence':'fHUeUB',
 'ai_contactability':'fFn8xY','ai_commercial_fit':'fxxDQQ','ai_lead_tier':'fYT0vU','ai_confidence':'fsj5Tu',
 'ai_primary_reason':'fLXobY','ai_information_gaps':'fckGLZ','ai_evidence':'fj5OiZ',
 'ai_high_value_customer_similarity':'fdlOPs','ai_expected_value_band':'fKZ81j',
 'ai_repeat_purchase_potential':'frToZy','ai_channel_value_potential':'fTVdpu',
 'ai_end_customer_value_potential':'flezkS','ai_value_potential_score':'fTnHbV',
 'ai_value_reasons':'fVByTe','ai_attribution_confidence':'fN4DcO',
 'contact_name':'f0WzXA','contact_email':'ftkBKr','contact_phone':'fRQqcy','contact_title':'fIt20Z',
 'contact_whatsapp':'fieFRq','linkedin_url':'fIjfiR','company_website':'fQ8kSl','company_address':'fPKRRA',
 'ai_outreach_email_subject':'f0Yti8','ai_outreach_email_body':'ffskAQ','outreach_status':'fV8if9',
 'contacted_at':'fxMuPL','last_email_sent_at':'fdOnmV','outreach_channel':'fhs0EN','next_action':'fKeBtp',
 'email_reply_status':'f9Eijq','responded_at':'fGHNFV','response_sentiment':'fnp1mz',
 'qualified_response':'fXTckA','outcome_notes':'fisll5','crm_relationship':'f1Klea',
 'human_customer_type':'f7B8lO','human_product_match':'fbqocb','human_commercial_fit':'fMLIXk',
 'human_lead_tier':'fCwL3m','human_confidence':'f7UKeE','ai_judgment_correct':'fS0Q2C',
 'correction_reason':'f97dgY','reviewer_userid':'fj0BWj','reviewed_at':'fqH37P',
 'should_enter_crm':'fl0BZQ','crm_customer_record_id':'fXFokZ',
}
TYPES={key:SCHEMA[value]['type'] for key,value in FIELDS.items()}


def target():
    """Validate configuration and return a fingerprint; never expose the URL."""
    webhook=os.getenv('UTIDE_LEADS_WEBHOOK_URL','').strip()
    sheet=os.getenv('UTIDE_LEADS_SHEET_ID','').strip()
    url=urlsplit(webhook)
    if url.scheme!='https' or not url.hostname or url.username or url.password:
        raise ValueError('UTIDE_LEADS_WEBHOOK_URL未配置为有效HTTPS地址')
    if not sheet:raise ValueError('UTIDE_LEADS_SHEET_ID未配置')
    fingerprint=hashlib.sha256(json.dumps({'webhook':webhook,'sheet':sheet},
        sort_keys=True).encode()).hexdigest()
    return {'webhook':webhook,'sheet':sheet,'fingerprint':fingerprint}


def _enum(field):
    return list(SCHEMA[field].get('enum') or [])


def _option(field, value):
    options=_enum(field)
    if options and value not in options:
        raise ValueError(f"{SCHEMA[field]['title']}不支持选项：{value}；未提交该字段")
    return value


def encode_cells(values):
    """Encode only supplied fields with their real schema types.

    Unknown values, options and not-yet-verified types raise instead of being
    coerced to text. Empty values are omitted, never used to clear remote cells.
    """
    unknown=set(values)-set(FIELDS)
    if unknown:
        raise ValueError('新线索表包含未映射字段：'+'、'.join(sorted(unknown)))
    cells={}
    for name,value in values.items():
        if value is None or (isinstance(value,str) and not value.strip()):
            continue
        field=FIELDS[name]; kind=TYPES[name]; title=SCHEMA[field]['title']
        if kind=='text':
            cells[field]=[{'type':'text','text':str(value)}]
        elif kind=='email':
            text=str(value).strip().lower()
            if not re.fullmatch(r'[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+',text):
                raise ValueError(f'{title}格式无效；未提交')
            cells[field]=text
        elif kind=='phone':
            digits=''.join(filter(str.isdigit,str(value)))
            if digits:cells[field]=digits
        elif kind=='url':
            text=str(value).strip()
            if not text.startswith(('http://','https://')):
                raise ValueError(f'{title}须为http(s)地址；未提交')
            cells[field]=[{'type':'url','text':text,'link':text}]
        elif kind in ('number','progress'):
            if kind=='progress' and not 0<=float(value)<=100:
                raise ValueError(f'{title}须在0至100之间；未提交')
            # Real progress encoding has not been verified against this sheet.
            if kind=='progress':
                raise ValueError(f'{title}的progress编码尚未在真实表验证；本次不提交')
            cells[field]=float(value)
        elif kind=='single_select':
            if name == 'outreach_status' and value in ('replied', 'no_reply'):
                # The target separates outreach from the independent reply column.
                value = 'contacted'
            cells[field]=single_select_cell(_option(field,str(value)))
        elif kind=='two_way_link_records':
            links = relation_cell(value)
            if links:
                cells[field] = links
        elif kind=='multiple_select':
            items=value if isinstance(value,(list,tuple,set)) else [value]
            encoded=[{'text':_option(field,str(item))} for item in items if str(item).strip()]
            if encoded:cells[field]=encoded
        elif kind=='date_time':
            if not isinstance(value,datetime) or value.tzinfo is None:
                raise ValueError(f'{title}须为带时区的时间；未提交')
            cells[field]=str(int(value.astimezone(ZoneInfo('Asia/Shanghai')).timestamp()*1000))
        elif kind=='user':
            cells[field]=[{'user_id':str(value)}]
        else:
            raise ValueError(f'{title}类型{kind}尚无已验证编码；未提交')
    return cells


def preflight():
    """Local settings/schema only: no HTTP call, no credentials in output."""
    target()
    return {'target':'ai_leads_20261119','webhook_configured':True,'sheet_id_configured':True,
            'mapped_fields':len(FIELDS),'schema_fields':len(SCHEMA),
            'unmapped_fields':[{'field_id':k,'title':v['title'],'type':v['type']} for k,v in SCHEMA.items() if k not in FIELDS.values()],
            'state':'local_schema_checked','http_called':False,'writes':False}
