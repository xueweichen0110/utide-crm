"""Channel-issued draft-saving authorization.

The trusted channel decides, from the user's own message, whether a generated or modified
mail should be saved to the user's drafts. The model never declares this authorization:
a grant is signed with the bridge key and verified here. Missing or invalid grant means
the existing preview + confirmation flow is used; it never means "save anyway".
"""
import base64
import hashlib
import hmac
import json
import re
import time

from app.access_control import bridge_key

CONTEXT = 'utide-save-grant-v1'
HEADER = 'x-utide-grant'
TOKEN_RE = re.compile(r'^v1\.[A-Za-z0-9_-]{1,2048}\.[A-Za-z0-9_-]{20,200}$')
MAX_CLOCK_SKEW = 60


def _b64u_json(value):
    padding = '=' * (-len(value) % 4)
    return json.loads(base64.urlsafe_b64decode(value + padding).decode('utf-8'))


def _signature(key, payload):
    return hmac.new(key, f'{CONTEXT}\n{payload}'.encode('utf-8'), hashlib.sha256).digest()


def _b64u(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def verify_save_grant(headers, actor, now=None, *, intents=('save','no_save')):
    """Return a verified grant dict or None. Never raises; never echoes token material."""
    if not actor:
        return None
    token = (headers or {}).get(HEADER)
    if not isinstance(token, str) or not TOKEN_RE.match(token):
        return None
    try:
        key = bridge_key()
        _, payload, provided = token.split('.')
        expected = _signature(key, payload)
        if not hmac.compare_digest(_b64u(expected), provided):
            return None
        claims = _b64u_json(payload)
    except Exception:
        return None
    now = time.time() if now is None else now
    if not isinstance(claims, dict) or claims.get('v') != 1:
        return None
    if claims.get('actor') != actor:
        return None
    if claims.get('intent') not in intents:
        return None
    exp, iat = claims.get('exp'), claims.get('iat')
    if not isinstance(exp, int) or not isinstance(iat, int):
        return None
    # exp/iat are milliseconds; convert before comparing with time.time() seconds.
    if iat / 1000 > now + MAX_CLOCK_SKEW or exp / 1000 <= now:
        return None
    if exp <= iat or exp - iat > 3600000:
        return None
    for field in ('session', 'task', 'jti'):
        if not isinstance(claims.get(field), str) or not claims[field] or len(claims[field]) > 512:
            return None
    return claims


def grant_allows_saving(headers, actor, now=None):
    grant = verify_save_grant(headers, actor, now=now)
    return bool(grant and grant['intent'] == 'save')


def grant_task(headers, actor, now=None):
    grant = verify_save_grant(headers, actor, now=now)
    return grant['task'] if grant else None


def verify_send_grant(headers, actor, now=None):
    return verify_save_grant({'x-utide-grant':(headers or {}).get('x-utide-send-grant')},actor,now,intents=('send',))

def issue_mail_review(context,draft_id,snapshot):
    now=int(time.time()*1000)
    scope={'draft_id':str(draft_id),'raw_hash':snapshot['raw_hash'],
        'subject_hash':hashlib.sha256(''.join(snapshot['payload']['subject'].split()).encode()).hexdigest()}
    claims={'v':1,'actor':context.get('transport_actor',context['actor']),'session':context['session'],'task':context['task'],
        'intent':'send_review','jti':scope['subject_hash'][:32],'iat':now,'exp':now+600000,'scope':scope}
    payload=_b64u(json.dumps(claims,separators=(',',':')).encode())
    return 'v1.'+payload+'.'+_b64u(_signature(bridge_key(),payload))

def issue_operation_review(context,intent,scope):
    if intent!='cleanup_review':raise ValueError('Unknown operation review')
    now=int(time.time()*1000)
    claims={'v':1,'actor':context.get('transport_actor',context['actor']),'session':context['session'],'task':context['task'],
        'intent':intent,'jti':scope['version_hash'][:32],'iat':now,'exp':now+600000,'scope':scope}
    payload=_b64u(json.dumps(claims,separators=(',',':')).encode())
    return 'v1.'+payload+'.'+_b64u(_signature(bridge_key(),payload))


def issue_batch_review(context, job_id, approval_hash):
    # A read-only review proof, not permission to send. Bound to the trusted session.
    now=int(time.time()*1000)
    claims={'v':1,'actor':context.get('transport_actor',context['actor']),'session':context['session'],'task':context['task'],
        'intent':'batch_review','jti':approval_hash[:32],'iat':now,'exp':now+1800000,
        'scope':{'send_batch_id':job_id,'approval_hash':approval_hash}}
    payload=_b64u(json.dumps(claims,separators=(',',':')).encode())
    return 'v1.'+payload+'.'+_b64u(_signature(bridge_key(),payload))

def verify_batch_send_grant(headers,actor,now=None):
    grant=verify_save_grant({'x-utide-grant':(headers or {}).get('x-utide-batch-send-grant')},actor,now,intents=('batch_send',))
    scope=(grant or {}).get('scope')
    if not isinstance(scope,dict) or set(scope)!= {'send_batch_id','approval_hash'}:return None
    if not isinstance(scope['send_batch_id'],str) or not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',scope['send_batch_id']):return None
    if not isinstance(scope['approval_hash'],str) or not re.fullmatch(r'[0-9a-f]{64}',scope['approval_hash']):return None
    return grant
