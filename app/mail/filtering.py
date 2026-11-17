"""Cheap header triage; uncertain messages are never declared customer replies."""
import re

SECURITY=re.compile(r'验证码|登录代码|校验码|一次性密码|重置密码|登录提醒|新设备登录|verification\s+code|sign[ -]?in\s+(?:code|to)|one[ -]?time\s+(?:code|password)|temporary.*(?:code|password)|password\s+reset|verify\s+(?:your\s+)?.*email\s+address|new\s+(?:sign[ -]?in|login)',re.I)
BUSINESS=re.compile(r'\b(?:quotation|purchase|sourcing|inquiry|invoice|order|specification|sample\s+request)\b|询价|报价|采购|订单|索样',re.I)

def classify(message):
    subject=str(message.get('Subject',''))
    if SECURITY.search(subject) and not BUSINESS.search(subject):return 'security_notice','security_subject'
    if message.get_content_type()=='multipart/report':return 'failure_notice','delivery_report'
    if str(message.get('Auto-Submitted','no')).lower()!='no' or message.get('X-Autoreply') or message.get('X-Autorespond'):
        return 'auto_reply','auto_response_header'
    thread=message.get('In-Reply-To') or message.get('References')
    if not thread and message.get('List-Unsubscribe') and str(message.get('Precedence','')).lower() in ('bulk','list','junk') and not BUSINESS.search(subject):
        return 'promotion','bulk_and_unsubscribe'
    return 'needs_review','no_confirmed_business_link'
