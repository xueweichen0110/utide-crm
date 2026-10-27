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


def verify_save_grant(headers, actor, now=None):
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
    if claims.get('intent') not in ('save', 'no_save'):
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
