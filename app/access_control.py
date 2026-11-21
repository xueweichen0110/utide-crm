"""Resource authorization and authenticated OpenClaw transport.

Local host operators are trusted. Model tools never receive the signing key.
Identity is supplied only by the plugin's runtime sender context, not model args.
"""
from dataclasses import dataclass
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import time
from pathlib import Path

from fastapi import HTTPException, Request
from psycopg.rows import dict_row
from app.db import get_connection

KEY_PATH = Path(__file__).resolve().parents[1] / '.private' / 'access_control' / 'bridge.key'


def bridge_key():
    # Provisioned at installation, never generated during requests.
    path = Path(os.getenv('UTIDE_BRIDGE_KEY_PATH') or KEY_PATH)
    if not path.is_absolute():
        raise ValueError('Bridge key path must be absolute')
    key = path.read_bytes().strip()
    if not key:
        raise ValueError('Bridge key must not be empty')
    return key


def trusted_bridge_peer(host):
    """Allow explicit private peers; forwarding headers never establish trust."""
    configured = os.getenv('UTIDE_TRUSTED_BRIDGE_NETWORKS')
    raw = configured if configured is not None else '127.0.0.1/32,::1/128'
    private_ranges = [ipaddress.ip_network(value) for value in
                      ('127.0.0.0/8', '10.0.0.0/8', '172.16.0.0/12',
                       '192.168.0.0/16', '::1/128', 'fc00::/7')]
    try:
        peer = ipaddress.ip_address(host)
        networks = [ipaddress.ip_network(value.strip()) for value in raw.split(',')]
        if not all(any(network.version == allowed.version and network.subnet_of(allowed)
                       for allowed in private_ranges) for network in networks):
            return False
        return any(peer in network for network in networks)
    except (ValueError, TypeError):
        return False


@dataclass(frozen=True)
class Principal:
    userid: str
    salesperson_id: str | None
    display_name: str
    permissions: frozenset[tuple[str, str]]

    def all(self, resource, action):
        return (resource, 'admin') in self.permissions or (resource, action + '_all') in self.permissions

    def require(self, resource, action, owner=None):
        if self.all(resource, action):
            return
        if ((resource, action + '_own') in self.permissions and owner is not None
                and owner == (self.salesperson_id if resource == 'crm' else self.userid)):
            return
        raise HTTPException(403, '无此资源操作权限')

    def scope(self, resource, action):
        if self.all(resource, action):
            return None
        owner = self.salesperson_id if resource == 'crm' else self.userid
        if owner and (resource, action + '_own') in self.permissions:
            return owner
        raise HTTPException(403, '无此资源操作权限')


def effective_grants(grants):
    """The AI lead pool is shared read-only; writing stays explicit.

    A shared pool never grants customer tables or mailbox bodies, and it must
    not hand every active account write access by default.
    """
    return frozenset(grants) | {('ai_crm', 'read_all')}


def load_principal(userid):
    if not userid:
        raise HTTPException(401, '缺少可信发送人身份')
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT wecom_userid, crm_salesperson_userid, display_name FROM agent_users WHERE wecom_userid=%s AND is_active', (userid,))
            user = cur.fetchone()
            if not user:
                raise HTTPException(403, '账号未授权或已停用')
            cur.execute('SELECT resource, scope FROM user_resource_permissions WHERE wecom_userid=%s', (userid,))
            grants = effective_grants((r['resource'], r['scope']) for r in cur.fetchall())
    return Principal(userid, user['crm_salesperson_userid'], user['display_name'], grants)


def audit(userid, resource, action, outcome, request_id, conn=None):
    def insert(c):
        with c.cursor() as cur:
            cur.execute('INSERT INTO resource_access_audit (wecom_userid, resource, action, outcome, request_id) VALUES (%s,%s,%s,%s,%s)',
                        (userid, resource, action, outcome, request_id))
    if conn is not None:
        insert(conn)
    else:
        with get_connection() as c:
            insert(c)
            c.commit()


async def authenticate(request: Request):
    h = request.headers
    actor, timestamp, nonce = (h.get('x-utide-actor',''), h.get('x-utide-timestamp',''), h.get('x-utide-nonce',''))
    chat = h.get('x-utide-chat','')
    request.state.audit_actor = None
    request.state.request_id = secrets.token_hex(16)
    if not request.client or not trusted_bridge_peer(request.client.host):
        raise HTTPException(401, '仅允许可信机器人传输')
    if not actor or len(actor)>128 or len(nonce)!=32 or not nonce.isalnum():
        raise HTTPException(401, '缺少可信发送人身份')
    try:
        if abs(time.time()-int(timestamp))>60:
            raise ValueError()
    except ValueError:
        raise HTTPException(401, '身份凭证已过期') from None
    parts = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > 12 * 1024 * 1024:
            raise HTTPException(413, '请求过大')
        parts.append(chunk)
    body = b''.join(parts)
    request._body = body  # Replay the verified bytes to FastAPI's body parser.
    target = request.url.path + ('?' + request.url.query if request.url.query else '')
    canonical = '\n'.join([timestamp, nonce, request.method, target, actor, chat, hashlib.sha256(body).hexdigest()])
    expected = hmac.new(bridge_key(), canonical.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, h.get('x-utide-signature','')):
        raise HTTPException(401, '身份凭证无效')
    request.state.audit_actor = actor
    request.state.request_id = nonce
    # Database uniqueness enforces replay prevention across workers and restarts.
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM access_request_nonces WHERE expires_at < NOW()")
            cur.execute("INSERT INTO access_request_nonces(nonce, expires_at) VALUES (%s, NOW()+INTERVAL '2 minutes') ON CONFLICT DO NOTHING RETURNING nonce", (nonce,))
            if cur.fetchone() is None:
                raise HTTPException(401, '身份凭证已使用')
        conn.commit()
    if chat != 'single':
        raise HTTPException(403, '客户及邮箱数据仅限机器人私聊访问')
    # Administrative mapping of verified transport IDs to existing CRM identities.
    # Never derive this relationship from model arguments or mailbox addresses.
    try:
        aliases = json.loads(os.getenv('UTIDE_BRIDGE_ACTOR_MAP_JSON') or '{}')
        if not isinstance(aliases, dict) or not all(
            isinstance(k, str) and isinstance(v, str)
            and 0 < len(k) <= 128 and 0 < len(v) <= 128
            and k == k.strip() and v == v.strip()
            for k, v in aliases.items()
        ):
            raise ValueError()
    except (ValueError, TypeError):
        raise HTTPException(503, '可信身份映射配置无效') from None
    return load_principal(aliases.get(actor, actor))


def reject_identity_parameters(value):
    """Reject identity/ownership claims at every nesting level."""
    forbidden = {'actor','actor_userid','user_id','userid','wecom_userid','sender_userid',
                 'salesperson_id','salesperson_userid','salesperson_name','salesperson',
                 'owner','owner_id','owner_userid','outreach_owner_userid'}
    if isinstance(value, dict):
        for k,v in value.items():
            if k.lower() in forbidden:
                raise HTTPException(403, '不允许通过工具参数指定身份或归属')
            reject_identity_parameters(v)
    elif isinstance(value, list):
        for item in value:
            reject_identity_parameters(item)
