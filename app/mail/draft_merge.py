"""Conservative plain-text three-way merge and signed mailbox revision proofs."""
import base64
import hashlib
import hmac
import json
import time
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


def issue_revision(actor,draft,uid,digest,grant=None,conflict=False,now=None,uidvalidity=None):
    grant=grant or {};now=time.time() if now is None else now
    claims={'actor':actor,'draft':str(draft),'uid':uid,'hash':digest,'exp':int(now)+600,
            'session':grant.get('session',''),'blocked_jti':grant.get('jti') if conflict else None}
    if uidvalidity is not None:claims['uidvalidity']=uidvalidity
    payload=_b64(json.dumps(claims,separators=(',',':')).encode())
    signature=_b64(hmac.new(bridge_key(),('utide-draft-revision-v1\n'+payload).encode(),hashlib.sha256).digest())
    return 'dr1.'+payload+'.'+signature


def verify_revision(token,actor,draft,grant=None,now=None):
    grant=grant or {};now=time.time() if now is None else now
    try:
        if not isinstance(token,str) or len(token)>4096:raise ValueError()
        version,payload,signature=token.split('.')
        wanted=_b64(hmac.new(bridge_key(),('utide-draft-revision-v1\n'+payload).encode(),hashlib.sha256).digest())
        if version!='dr1' or not hmac.compare_digest(signature,wanted):raise ValueError()
        claims=json.loads(base64.urlsafe_b64decode(payload+'='*(-len(payload)%4)))
        if claims['actor']!=actor or claims['draft']!=str(draft) or not now<claims['exp']<=now+600:raise ValueError()
        if claims['session'] and claims['session']!=grant.get('session'):raise ValueError()
        if claims.get('blocked_jti') and claims['blocked_jti']==grant.get('jti'):raise ValueError()
        return claims
    except (ValueError,TypeError,KeyError,UnicodeError):
        raise ValueError('草稿版本已变化或凭证无效，请重新读取本人草稿。') from None
