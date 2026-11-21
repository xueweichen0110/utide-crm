"""Normalize company and contact records for AI lead intake."""
from copy import deepcopy
import hashlib
import json
import re


def partition_contacts(contacts):
    public, people, seen = [], [], {}
    for raw in contacts:
        item = deepcopy(raw)
        name = str(item.get('name') or item.get('contact_name') or '').strip()
        email = str(item.get('email') or '').strip().lower()
        if email and not re.fullmatch(r'[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+', email):
            raise ValueError('邮箱格式无效；请修正该联系方式，或留空后补充')
        kind = item.get('kind') or ('person' if name else '')
        if kind not in ('person', 'company_public'):
            raise ValueError('请确认该邮箱是公司公共邮箱还是个人邮箱；尚未写入该联系方式')
        if kind == 'company_public' and (name or not email):
            raise ValueError('公司公共邮箱须提供邮箱且姓名留空；请核对联系方式分类')
        if kind == 'person' and not (name or email):
            raise ValueError('个人联系方式至少提供姓名或邮箱；不创建占位联系人')
        item.update(name=name, email=email, kind=kind,
                    title=str(item.get('title') or '').strip(),
                    phone=str(item.get('phone') or '').strip())
        # No-email contacts with the same name but differing details are not silently merged.
        key = ('email', email) if email else ('person', name, item['title'], item['phone'])
        item['contact_id'] = hashlib.sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()
        item['verified'] = False
        if key in seen:
            previous = seen[key]
            if any(previous.get(k) and item.get(k) and previous[k] != item[k]
                   for k in ('name', 'kind', 'title', 'phone')):
                raise ValueError('同一邮箱的姓名、分类或联系方式冲突；请确认后重新预览')
            for key_name, value in item.items():
                if value and not previous.get(key_name):
                    previous[key_name] = value
            continue
        seen[key] = item
        (public if kind == 'company_public' else people).append(item)
    return public, people


def merge_sources(existing, incoming):
    """Existing source TEXT remains authoritative; no new source column/table."""
    values = []
    for value in [existing, incoming]:
        for label in re.split(r'[;；\n]', str(value or '')):
            label = label.strip()
            if label and label.casefold() not in {x.casefold() for x in values}:
                values.append(label)
    return '; '.join(values)


def normalize_record(record):
    name = str(record.get('company_name') or '').strip()
    if not name:
        raise ValueError('请提供公司名称；其他非必填信息可以稍后补充')
    public, people = partition_contacts(record.get('contacts') or [])
    contacts = public + people
    marked = [item for item in public if item.get('primary') is True]
    if len(marked) > 1:
        raise ValueError('只能指定一个主联系人；请确认后重新预览')
    if len(public) > 1 and not marked:
        raise ValueError('该线索有多个公共邮箱，请指定主记录使用哪一个（primary=true）')
    primary = marked[0] if marked else (public[0] if public else None)
    return {'company_name': name, 'contacts': contacts, 'primary_contact': primary,
            'source': merge_sources('', record.get('source') or ''),
            'original': deepcopy(record)}


def check_mail_evidence(mail, company, quote, address, exclude=()):
    """Verbatim company and external-address guards for auto intake.

    Own mailbox, own sender and explicitly excluded addresses never count as
    external evidence. Raises instead of guessing.
    """
    text = str(mail.get('body_text') or '') + '\n' + str(mail.get('subject') or '')
    if not quote or quote not in text:
        raise ValueError('原文依据未在邮件中逐字出现；未写入')
    if not company or company.casefold() not in text.casefold():
        raise ValueError('公司名称未在邮件原文出现；未写入')
    return check_external_address(mail, address, exclude)


def check_external_address(mail, address, exclude=()):
    own = {str(mail.get('mailbox') or '').strip().casefold()}
    own |= {str(item).strip().casefold() for item in (exclude or ())
            if str(item or '').strip()}
    if mail.get('direction') == 'inbound':
        external = {str(mail.get('sender_email') or '').strip().casefold()} - own
    else:
        own.add(str(mail.get('sender_email') or '').strip().casefold())
        external = {str(item).strip().casefold()
                    for item in (mail.get('recipient_emails') or [])} - own
    if str(address or '').strip().casefold() not in external:
        raise ValueError('联系人邮箱不在该邮件的外部地址中；未写入，请核对邮件发件人、收件人及排除名单后重新提供外部联系人')
    return sorted(item for item in external if item)
