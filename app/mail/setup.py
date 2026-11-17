"""Private-chat bearer invitations and encrypted mailbox configuration storage."""
import hashlib
import html
import imaplib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time
from contextlib import contextmanager
from urllib.parse import urlsplit
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = ROOT / '.private' / 'mail_setup'


def init_store():
    PRIVATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(PRIVATE.parent, 0o700)
    os.chmod(PRIVATE, 0o700)


def key_file(name, factory):
    init_store()
    path = PRIVATE / name
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return path.read_bytes()
    with os.fdopen(fd, 'wb') as f:
        f.write(factory())
    return path.read_bytes()


def bridge_key():
    return key_file('bridge.key', lambda: secrets.token_urlsafe(32).encode()).decode()


@contextmanager
def db():
    init_store()
    path = PRIVATE / 'invitations.sqlite'
    conn = sqlite3.connect(path, timeout=10)
    try:
        os.chmod(path, 0o600)
        with conn:
            conn.execute('CREATE TABLE IF NOT EXISTS invitations (digest TEXT PRIMARY KEY, actor TEXT, expires INTEGER)')
            yield conn
    finally:
        conn.close()


def base_url():
    value = os.getenv('MAIL_SETUP_PUBLIC_URL', '').rstrip('/')
    url = urlsplit(value)
    if (url.scheme != 'https' or not url.hostname or url.hostname in ('localhost', '127.0.0.1', '::1')
            or url.username or url.password or url.path not in ('', '/') or url.query or url.fragment):
        raise ValueError('个人邮箱配置页面尚未开放：请管理员配置可访问的独立HTTPS地址。请勿在聊天中发送授权码。')
    return value


def authorized(actor):
    from app.mail.accounts import authorize_mail, account_configs
    if actor not in account_configs():
        raise ValueError('此账号未配置自助邮箱绑定')
    authorize_mail(actor, 'write')


def issue(actor):
    origin = base_url()
    authorized(actor)
    token = secrets.token_urlsafe(32)
    with db() as conn:
        conn.execute('DELETE FROM invitations WHERE actor=? OR expires<?', (actor, time.time()))
        conn.execute('INSERT INTO invitations VALUES (?,?,?)',
                     (hashlib.sha256(token.encode()).hexdigest(), actor, int(time.time()) + 600))
    return origin + '/#' + token  # Fragment never enters server access logs.


def token_actor(token, consume=False):
    if not isinstance(token, str) or len(token) > 128:
        raise ValueError('链接无效或已过期，请回机器人重新申请。')
    digest = hashlib.sha256(token.encode()).hexdigest()
    with db() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT actor, expires FROM invitations WHERE digest=?', (digest,)).fetchone()
        if not row or row[1] < time.time():
            raise ValueError('链接无效或已过期，请回机器人重新申请。')
        authorized(row[0])
        if consume:
            conn.execute('DELETE FROM invitations WHERE digest=?', (digest,))
        return row[0]


def saved_account(actor):
    from app.mail.accounts import account_configs
    if actor not in account_configs():
        raise ValueError('未绑定邮箱')
    path = PRIVATE / (actor + '.enc')
    if not path.exists():
        return None
    cipher = Fernet(key_file('encryption.key', Fernet.generate_key))
    return json.loads(cipher.decrypt(path.read_bytes()))


SIGNATURE_PLACEHOLDER = '{{SIGNATURE}}'
SIGNATURE_MAX_LENGTH = 4000


def _write_account(actor, payload):
    cipher = Fernet(key_file('encryption.key', Fernet.generate_key))
    temp = PRIVATE / (actor + '.' + secrets.token_hex(8) + '.tmp')
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(cipher.encrypt(json.dumps(payload).encode()))
    temp.replace(PRIVATE / (actor + '.enc'))


def save_account(token, password, signature, history_days=None):
    actor = token_actor(token, consume=True)
    return save_credentials(actor, password, signature)


def save_credentials(actor, password, signature=None):
    """Trusted terminal binding; reuse encrypted storage without web invitations."""
    from app.mail.accounts import account_configs
    authorized(actor)
    if not isinstance(password, str) or not 1 <= len(password) <= 512:
        raise ValueError('请填写有效授权码。')
    address = account_configs()[actor]['address']
    # Fixed server; user cannot turn the credential form into an SSRF client.
    mailbox = imaplib.IMAP4_SSL('imap.exmail.qq.com', 993, timeout=15)
    try:
        mailbox.login(address, password)
    except Exception:
        raise ValueError('邮箱连接验证失败。请核对授权码和IMAP是否已开启。') from None
    finally:
        try: mailbox.logout()
        except Exception: pass
    existing = saved_account(actor) or {}
    final_signature = existing.get('signature') if signature is None else signature
    payload = {'address': address, 'password': password,
               'verified_at': int(time.time())}
    if final_signature:
        payload['signature'] = str(final_signature).strip()
    _write_account(actor, payload)
    return {'sync_status':'not_requested','message':'邮箱凭据验证通过，已保存，未导入历史邮件。实时服务启用连接后记录新增收发邮件；草稿不代表已发送。'}


def signature_pair(actor):
    """Bound mailbox signature as (plain, html); HTML is not managed."""
    try:
        saved = saved_account(actor)
    except ValueError:
        return None
    text = (saved or {}).get('signature') or ''
    return (text, None) if text else None


def set_signature(actor, signature):
    authorized(actor)
    if not isinstance(signature, str) or not signature.strip():
        raise ValueError('签名不能为空；如需取消请直接说明取消签名。')
    if len(signature) > SIGNATURE_MAX_LENGTH:
        raise ValueError(f'签名超过{SIGNATURE_MAX_LENGTH}字。')
    saved = saved_account(actor)
    if not saved:
        raise ValueError('尚未绑定邮箱，无法设置签名。')
    saved['signature'] = signature.strip()
    _write_account(actor, saved)
    return saved['address']


def clear_signature(actor):
    authorized(actor)
    saved = saved_account(actor)
    if not saved:
        return None
    saved.pop('signature', None)
    _write_account(actor, saved)
    return saved['address']


def resolve_signature(actor, body):
    """Replace the signature placeholder with the bound signature; no placeholder means no signature."""
    if not isinstance(body, str) or SIGNATURE_PLACEHOLDER not in body:
        return body
    try:
        saved = saved_account(actor)
    except ValueError:
        saved = None
    text = ((saved or {}).get('signature') or '').rstrip()
    cleaned = body.replace(SIGNATURE_PLACEHOLDER, '').rstrip()
    return (cleaned + '\n\n' + text) if text else cleaned
