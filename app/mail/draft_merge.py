"""Conservative plain-text three-way merge and signed mailbox revision proofs."""
import base64
import hashlib
import hmac
import json
import time
import logging
import os
from difflib import SequenceMatcher
from app.access_control import bridge_key


class MergeConflict(ValueError):
    pass


def merge_text(base,current,proposed):
    if proposed==base or proposed==current:return current
    if current==base:return proposed
    original=base.splitlines()
    if max(len(original),len(current.splitlines()),len(proposed.splitlines()))>1000:
        raise MergeConflict('Long text requires explicit review')
    def edits(text):
        lines=text.splitlines()
        return [(a,b,lines[c:d]) for tag,a,b,c,d in SequenceMatcher(None,original,lines,autojunk=False).get_opcodes() if tag!='equal']
    existing=edits(current);requested=edits(proposed)
    combined=list(existing)
    for edit in requested:
        if edit in existing:continue
        a,b,_=edit
        for c,d,_ in existing:
            if (max(a,c)<min(b,d) or (a==b and c==d and a==c)
                or (a==b and c<a<d) or (c==d and a<c<b)):
                raise MergeConflict('Both versions edit the same location')
        combined.append(edit)
    for a,b,lines in sorted(combined,key=lambda e:(e[0],e[1]),reverse=True):original[a:b]=lines
    final_newline=current.endswith('\n') if proposed.endswith('\n')==base.endswith('\n') else proposed.endswith('\n')
    return '\n'.join(original)+('\n' if final_newline else '')


def merge_fields(base,current,proposed):
    result={};conflicts=[]
    for key in ('subject','to','body'):
        original=base.get(key,'');live=current.get(key,'');wanted=proposed.get(key,'')
        try:
            if key=='body':result[key]=merge_text(original,live,wanted)
            elif wanted==original or wanted==live:result[key]=live
            elif live==original:result[key]=wanted
            else:raise MergeConflict(key)
        except MergeConflict:conflicts.append(key)
    return result,conflicts


def _b64(raw):return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def _diagnostic(event, token=None, **fields):
    """Opt-in administrator telemetry; must not change execution outcomes."""
    if os.environ.get('UTIDE_DRAFT_DIAGNOSTICS') != '1':return
    try:
        if isinstance(token,str):
            fields.update(token_length=len(token), token_tag=hmac.new(
                bridge_key(), b'utide-edit-diag-v1\n'+token.encode(), hashlib.sha256).hexdigest()[:24])
        logging.getLogger('utide.mail.edit_diag').warning('draft_edit_diagnostic %s',
            json.dumps(dict(event=event, **fields), separators=(',',':')))
    except Exception:
        pass  # Diagnostic failures must never change validation or write behavior.


def issue_revision(actor,draft,uid,digest,grant=None,conflict=False,now=None,uidvalidity=None):
    grant=grant or {};now=time.time() if now is None else now
    claims={'actor':actor,'draft':str(draft),'uid':uid,'hash':digest,'exp':int(now)+600,
            'session':grant.get('session',''),'blocked_jti':grant.get('jti') if conflict else None}
    if uidvalidity is not None:claims['uidvalidity']=uidvalidity
    payload=_b64(json.dumps(claims,separators=(',',':')).encode())
    signature=_b64(hmac.new(bridge_key(),('utide-draft-revision-v1\n'+payload).encode(),hashlib.sha256).digest())
    token='dr1.'+payload+'.'+signature
    _diagnostic('revision_issued',token)
    return token


def verify_revision(token,actor,draft,grant=None,now=None):
    grant=grant or {};now=time.time() if now is None else now
    reason='token_type_or_size'
    try:
        if not isinstance(token,str) or len(token)>4096:raise ValueError()
        reason='token_structure'
        version,payload,signature=token.split('.')
        reason='signature_or_version'
        wanted=_b64(hmac.new(bridge_key(),('utide-draft-revision-v1\n'+payload).encode(),hashlib.sha256).digest())
        if version!='dr1' or not hmac.compare_digest(signature,wanted):raise ValueError()
        reason='claims_encoding'
        claims=json.loads(base64.urlsafe_b64decode(payload+'='*(-len(payload)%4)))
        reason='actor_binding'
        if claims['actor']!=actor:raise ValueError()
        reason='draft_binding'
        if claims['draft']!=str(draft):raise ValueError()
        reason='expiry_window'
        if not now<claims['exp']<=now+600:raise ValueError()
        reason='session_binding'
        if claims['session'] and claims['session']!=grant.get('session'):raise ValueError()
        reason='blocked_authorization'
        if claims.get('blocked_jti') and claims['blocked_jti']==grant.get('jti'):raise ValueError()
        _diagnostic('revision_verified',token)
        return claims
    except (ValueError,TypeError,KeyError,UnicodeError):
        _diagnostic('revision_rejected',token,reason=reason)
        raise ValueError('草稿版本已变化或凭证无效，请重新读取本人草稿。') from None
