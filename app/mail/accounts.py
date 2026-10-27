"""Named mailbox routing. No fallback to the owner's password or signature."""
import os
import json
import re
from pathlib import Path

MAIL_ACCOUNTS = {
    'QiGang': ('qigang@utidebio.com', 'QIGANG'),
    'WangRenYou': ('michael@utidebio.com', 'WANGRENYOU'),
}


def account_configs(environ=None):
    """Administrator-only mapping; never accepts identity or hosts from tool input."""
    env = os.environ if environ is None else environ
    result = {actor: {'address': address, 'password_env': f'WECOM_MAIL_{suffix}_APP_PASSWORD'}
              for actor, (address, suffix) in MAIL_ACCOUNTS.items()}
    raw = env.get('UTIDE_MAIL_ACCOUNTS_JSON')
    if raw:
        try:
            configured = json.loads(raw)
            if not isinstance(configured, dict):
                raise ValueError()
            for actor, config in configured.items():
                if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', actor):
                    raise ValueError()
                if not isinstance(config, dict) or set(config) - {'address', 'password_env', 'sent_folder', 'drafts_folder'}:
                    raise ValueError()
                if not re.fullmatch(r'[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+', config.get('address', '')):
                    raise ValueError()
                if not re.fullmatch(r'[A-Z][A-Z0-9_]*', config.get('password_env', '')):
                    raise ValueError()
                for key in ('sent_folder', 'drafts_folder'):
                    if key in config and (not isinstance(config[key], str) or not config[key] or
                                          any(c in config[key] for c in '\r\n\x00')):
                        raise ValueError()
                folders = [config.get('sent_folder', 'Sent Messages'), config.get('drafts_folder', 'Drafts')]
                if len({f.casefold() for f in folders + ['INBOX']}) != 3:
                    raise ValueError()
                result[actor] = {**config, 'address': config['address'].lower()}
        except (ValueError, TypeError):
            raise ValueError('管理员邮箱映射配置无效。') from None
    addresses = [v['address'].lower() for v in result.values()]
    if len(addresses) != len(set(addresses)):
        raise ValueError('试验邮箱必须独立绑定，不能分配给多名销售。')
    return result


def mail_environment(actor, environ=None):
    source = dict(os.environ if environ is None else environ)
    if not actor:
        raise ValueError('缺少邮箱用户身份')
    configs = account_configs(source)
    if actor not in configs:
        raise ValueError('此用户尚未绑定独立邮箱，禁止使用默认邮箱。')
    config = configs[actor]
    address = config['address']
    from app.mail.setup import saved_account
    saved = saved_account(actor) if environ is None else None
    key = config['password_env']
    if saved and saved.get('address') != address:
        raise ValueError('邮箱绑定已变更，请重新配置授权码。')
    password = saved['password'] if saved else source.get(key)
    if not password:
        raise ValueError(f'{address} 尚未配置授权码：{key}。不会使用其他人的邮箱。')
    for item in configs.values():
        source.pop(item['password_env'], None)
    for name in list(source):
        if name.startswith('WECOM_MAIL_') and name.endswith('_APP_PASSWORD'):
            source.pop(name, None)
    source['WECOM_MAIL_USERNAME'] = address
    source['WECOM_MAIL_IMAP_HOST'] = 'imap.exmail.qq.com'
    source['WECOM_MAIL_IMAP_PORT'] = '993'
    source['WECOM_MAIL_APP_PASSWORD'] = password
    source['WECOM_MAIL_SIGNATURE_DIR'] = str(Path('data/mail_signatures') / actor)
    source['WECOM_MAIL_NAMED_ACCOUNT'] = actor
    for key, env_key, default in [('sent_folder', 'WECOM_MAIL_SENT_FOLDER', 'Sent Messages'),
                                  ('drafts_folder', 'WECOM_MAIL_DRAFTS_FOLDER', 'Drafts')]:
        source[env_key] = config.get(key, default)
    return source


def authorize_mail(actor, action, principal=None):
    from app.access_control import load_principal
    principal = principal or load_principal(actor)
    if principal.userid != actor:
        raise ValueError('邮箱身份不匹配')
    address = account_configs().get(actor, {}).get('address', '')
    if not address:
        raise ValueError('此用户未绑定邮箱')
    principal.require('mail:' + address, action, actor)
    return address
