"""Named mailbox routing. No fallback to the owner's password or signature."""
import os
from pathlib import Path

MAIL_ACCOUNTS = {
    'QiGang': ('qigang@utidebio.com', 'QIGANG'),
    'WangRenYou': ('michael@utidebio.com', 'WANGRENYOU'),
}


def mail_environment(actor, environ=None):
    source = dict(os.environ if environ is None else environ)
    if not actor:
        raise ValueError('缺少邮箱用户身份')
    if actor == 'cxw':
        source.pop('WECOM_MAIL_NAMED_ACCOUNT', None)
        return source
    if actor not in MAIL_ACCOUNTS:
        raise ValueError('此用户尚未绑定独立邮箱，禁止使用默认邮箱。')
    address, suffix = MAIL_ACCOUNTS[actor]
    from app.agent.mail_setup import saved_account
    saved = saved_account(actor) if environ is None else None
    key = f'WECOM_MAIL_{suffix}_APP_PASSWORD'
    password = saved['password'] if saved else source.get(key)
    if not password:
        raise ValueError(f'{address} 尚未配置授权码：{key}。不会使用其他人的邮箱。')
    source['WECOM_MAIL_USERNAME'] = address
    source['WECOM_MAIL_IMAP_HOST'] = 'imap.exmail.qq.com'
    source['WECOM_MAIL_IMAP_PORT'] = '993'
    source['WECOM_MAIL_APP_PASSWORD'] = password
    source['WECOM_MAIL_SIGNATURE_DIR'] = str(Path('data/mail_signatures') / actor)
    source['WECOM_MAIL_NAMED_ACCOUNT'] = actor
    return source


def authorize_mail(actor, action, principal=None):
    from app.access_control import load_principal
    principal = principal or load_principal(actor)
    if principal.userid != actor:
        raise ValueError('邮箱身份不匹配')
    if actor == 'cxw':
        address = os.environ.get('WECOM_MAIL_USERNAME', '').lower()
    else:
        address = MAIL_ACCOUNTS.get(actor, ('', ''))[0]
    if not address:
        raise ValueError('此用户未绑定邮箱')
    principal.require('mail:' + address, action, actor)
    return address
