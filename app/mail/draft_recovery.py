"""Bounded, evidence-based recovery of client-rewritten drafts; no model calls."""
from email import policy
from email.parser import BytesParser, BytesHeaderParser
from email.utils import getaddresses
import hashlib

from app.mail.pilot import DraftConflict,RECIPIENT_RE


def _addresses(message,name):
    values=message.get_all(name,[])
    if len(values)>1:raise ValueError('Duplicate address header')
    result=[address for _,address in getaddresses([str(v) for v in values]) if address]
    defects=[d for v in values for d in getattr(v,'defects',())]
    if defects:
        # Some clients quote RFC2047 display names. These two presentation-only
        # defects do not change the mailbox; routing comparisons still apply.
        allowed={'encoded word inside quoted string','missing trailing whitespace after encoded-word'}
        if (len(result)!=1 or not RECIPIENT_RE.fullmatch(result[0])
                or any(type(d).__name__!='InvalidHeaderDefect' or str(d) not in allowed for d in defects)):
            raise ValueError('Malformed address header')
    return sorted(address.casefold() for address in result)


def _headers_match(message,expected,allow_to_change=False):
    for name in ('From','To','Cc','Bcc','Sender','Reply-To','Subject','Message-ID',
                 'X-Utide-Draft-ID','In-Reply-To','References','Content-Type','Content-Transfer-Encoding','MIME-Version'):
        if len(message.get_all(name,[]))>1:raise ValueError('Duplicate critical header')
    if any(name.lower().startswith('resent-') for name in message.keys()):raise ValueError('Resent draft')
    for name in ('Subject','Message-ID','Content-Type','Content-Transfer-Encoding','MIME-Version','In-Reply-To','References'):
        if any(getattr(value,'defects',()) for value in message.get_all(name,[])):
            raise ValueError('Malformed critical header')
    if message.get_all('Sender',[]) or message.get_all('Reply-To',[]):raise ValueError('Changed sender routing')
    if _addresses(message,'From')!=_addresses(expected,'From'):raise ValueError('Changed sender')
    for name in ('Cc','Bcc'):
        if _addresses(message,name):raise ValueError('Additional recipient')
    to=_addresses(message,'To')
    if len(to)>1 or (not allow_to_change and to!=_addresses(expected,'To')):raise ValueError('Changed recipient')
    for name in ('In-Reply-To','References'):
        if [str(v) for v in message.get_all(name,[])]!=[str(v) for v in expected.get_all(name,[])]:
            raise ValueError('Changed thread')
    return to[0] if to else ''


def _decode(part):
    data=part.get_payload(decode=True)
    if not isinstance(data,bytes):raise ValueError('Missing text body')
    text=data.decode(part.get_content_charset() or 'ascii',errors='strict').replace('\r\n','\n')
    return text[:-1] if text.endswith('\n') else text


def parse_live(raw,old,recovered=False):
    from app.mail.pilot import build_message
    from app.mail.draft_html import update_html
    from app.mail.attachments import MAX_RAW,unwrap_attachments
    if not raw or len(raw)>(MAX_RAW if old['payload'].get('attachments') else 200000):raise ValueError('Draft size unsupported')
    message=BytesParser(policy=policy.default).parsebytes(raw)
    expected=build_message(old['mailbox'],old['id'],{k:v for k,v in old['payload'].items() if k!='attachments'})
    allow_to_change=not recovered and not (old['payload'].get('target_kind') or old['payload'].get('reply_id'))
    recipient=_headers_match(message,expected,allow_to_change)
    identity=message.get_all('X-Utide-Draft-ID',[])
    if recovered:
        if identity or str(message.get('Subject',''))!=str(expected['Subject']):raise ValueError('Recovery identity mismatch')
    elif [str(v).strip() for v in identity]!=[str(old['id'])]:raise ValueError('Draft identity mismatch')
    if len(message.get_all('Message-ID',[]))!=1 or not str(message['Message-ID']).strip():raise ValueError('Missing message identity')
    body_message=unwrap_attachments(message,old['payload'].get('attachments',[]))
    parts=list(body_message.walk())
    if any(p.defects or p.get_filename() or p.get_content_disposition() is not None for p in parts):
        raise ValueError('Unsupported MIME or attachment')
    for part in parts:
        if any(len(part.get_all(name,[]))>1 for name in ('Content-Type','Content-Transfer-Encoding','MIME-Version')):
            raise ValueError('Duplicate MIME header')
    html=None
    if body_message.get_content_type()=='text/plain' and not body_message.is_multipart():plain=body_message
    elif body_message.get_content_type()=='multipart/alternative' and body_message.is_multipart():
        children=list(body_message.iter_parts())
        if len(children)!=2 or [p.get_content_type() for p in children]!=['text/plain','text/html'] or any(p.is_multipart() for p in children):
            raise ValueError('Unsupported MIME alternatives')
        plain=children[0];html=_decode(children[1])
    else:raise ValueError('Unsupported MIME structure')
    body=_decode(plain).rstrip();subject=str(message.get('Subject',''))
    if len(body)>30000 or len(subject)>300 or not subject.strip():raise ValueError('Draft too large')
    if html is not None:update_html(html,body,body)  # Validate both representations before merging.
    # Client-save recovery is decided by unique subject+exact envelope+thread
    # among all bounded candidates, not by unchanged body text. The user may
    # have intentionally edited any paragraph. snapshot() freezes UID/version.
    return {'payload':{**{k:v for k,v in old['payload'].items() if not k.startswith('_')},
                       'subject':subject,'to':recipient,'body':body},'html_body':html}


def uidvalidity(box):
    kind,values=box.response('UIDVALIDITY')
    value=values[0] if kind and values else None
    if not isinstance(value,bytes) or not value.isdigit() or int(value)<1:
        raise DraftConflict('draft_version_changed','无法确认草稿箱版本，已停止；未新建。')
    return value.decode('ascii')


def _fetch(box,uid,headers=False,limit=200000):
    from app.mail.attachments import MAX_RAW
    if not 0<limit<=MAX_RAW:raise ValueError('Invalid draft bound')
    spec='(BODY.PEEK[HEADER])' if headers else f'(BODY.PEEK[]<0.{limit+1}>)'
    status,parts=box.uid('FETCH',uid,spec)
    raw=next((p[1] for p in (parts or []) if isinstance(p,tuple) and len(p)>1 and isinstance(p[1],bytes)),b'') if status=='OK' else b''
    if not raw or len(raw)>(64000 if headers else limit):
        raise DraftConflict('draft_read_failed','未能完整核对草稿候选，已停止；未新建。')
    return raw


def snapshot(box,uid,raw,old,recovered=False):
    try:result=parse_live(raw,old,recovered)
    except (ValueError,TypeError,LookupError,UnicodeError):
        raise DraftConflict('draft_merge_unsupported','原稿格式、身份或HTML内容无法安全合并，请在邮箱核对；未新建。') from None
    from app.mail.attachments import MAX_RAW
    result.update(uid=uid.decode('ascii'),raw_hash=hashlib.sha256(raw.replace(b'\r\n',b'\n')).hexdigest(),
                  read_limit=MAX_RAW if old['payload'].get('attachments') else 200000,
                  uidvalidity=uidvalidity(box),recovered_identity=recovered)
    return result


def recover_snapshot(box,old):
    if old['payload'].get('attachments'):
        raise DraftConflict('draft_not_found','未找到带原标识的附件草稿；不按主题猜测或重建。',0)
    from app.mail.pilot import build_message
    status,found=box.uid('SEARCH',None,'UNDELETED','ALL')
    if status!='OK':raise DraftConflict('draft_lookup_failed','草稿候选查询失败；未新建。')
    uids=list(dict.fromkeys(found[0].split())) if found and found[0] else []
    if len(uids)>50:raise DraftConflict('draft_lookup_limit','草稿候选过多，无法完整核对；未新建。')
    expected=build_message(old['mailbox'],old['id'],old['payload']);matches=[];unverified=0
    for uid in uids:
        header=BytesHeaderParser(policy=policy.default).parsebytes(_fetch(box,uid,True))
        if header.get_all('X-Utide-Draft-ID',[]) or str(header.get('Subject',''))!=str(expected['Subject']):continue
        try:_headers_match(header,expected)
        except ValueError:continue
        raw=_fetch(box,uid)
        try:parse_live(raw,old,True)
        except (ValueError,TypeError,LookupError,UnicodeError):
            unverified+=1;continue
        matches.append((uid,raw))
    if unverified:
        raise DraftConflict('draft_recovery_unsupported','存在同主题候选但身份、线程、格式或附件未通过完整核验，已停止；原稿未改，不新建。')
    if len(matches)!=1:
        raise DraftConflict('draft_ambiguous' if matches else 'draft_not_found',
            f'完整核对后发现{len(matches)}封可恢复原稿，无法唯一定位；已停止，不新建替代稿。',len(matches))
    uid,raw=matches[0]
    return snapshot(box,uid,raw,old,True)


def frozen_uid(box,proof):
    if uidvalidity(box)!=proof['uidvalidity']:
        raise DraftConflict('draft_version_changed','草稿箱版本已变化，已停止保存。')
    status,found=box.uid('SEARCH',None,'UNDELETED','UID',proof['uid'])
    uids=found[0].split() if status=='OK' and found and found[0] else []
    uid=proof['uid'].encode('ascii')
    if uids!=[uid]:raise DraftConflict('draft_version_changed','原稿位置已变化，已停止保存。')
    raw=_fetch(box,uid,limit=proof.get('read_limit',200000))
    if hashlib.sha256(raw.replace(b'\r\n',b'\n')).hexdigest()!=proof['raw_hash']:
        raise DraftConflict('draft_content_changed','读取后原稿又有变化，已停止保存。')
    return uid
