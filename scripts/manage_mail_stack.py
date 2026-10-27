"""Materialize API and listener settings from one administrator-owned source."""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

MAIL_KEYS=('UTIDE_MAIL_MAX_USERS','UTIDE_MAIL_SETUP_MODE','UTIDE_MAIL_PILOT_USERS','UTIDE_MAIL_ACCOUNTS_JSON')


def shared_environment(settings):
    if set(settings)!={'max_users','setup_mode','users','accounts'}:
        raise ValueError('邮箱配置字段应为max_users/setup_mode/users/accounts。')
    limit=settings['max_users'];users=settings['users'];accounts=settings['accounts']
    if type(limit) is not int or not 1<=limit<=999999999 or settings['setup_mode']!='admin':
        raise ValueError('人数上限须为正整数，当前绑定模式须为admin。')
    if not isinstance(users,list) or not all(isinstance(u,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,100}',u) for u in users):
        raise ValueError('开通名单无效。')
    if len(users)!=len(set(users)) or len(users)>limit or not isinstance(accounts,dict):
        raise ValueError('名单重复、人数超限或映射无效。')
    addresses=[]
    for actor,config in accounts.items():
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',actor) or not isinstance(config,dict) or set(config)-{'address','password_env','sent_folder','drafts_folder'}:
            raise ValueError('映射只允许邮箱地址、备用变量名和目录，不允许填写密码。')
        if not re.fullmatch(r'[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+',config.get('address','')) or not re.fullmatch(r'[A-Z][A-Z0-9_]*',config.get('password_env','')):
            raise ValueError('邮箱地址或备用变量名无效。')
        folders=[config.get('sent_folder','Sent Messages'),config.get('drafts_folder','Drafts'),'INBOX']
        if any(not isinstance(f,str) or not f or any(c in f for c in '\r\n\x00') for f in folders) or len({f.casefold() for f in folders})!=3:
            raise ValueError('邮箱目录无效或重复。')
        addresses.append(config['address'].lower())
    if len(addresses)!=len(set(addresses)) or any(user not in accounts for user in users):
        raise ValueError('邮箱不能重复分配；名单中的用户必须有映射。')
    return dict(zip(MAIL_KEYS,[str(limit),'admin',','.join(users),json.dumps(accounts,ensure_ascii=False)]))


def render(base,settings):
    config=deepcopy(base);env=shared_environment(settings)
    databases={'utide-mail-production':'utide_crm','utide-mail-test':'utide_test'}
    project=config.get('name')
    if project not in databases: raise ValueError('不是已知邮箱项目。')
    for service in ('api','mail-idle'):
        current=config['services'][service].setdefault('environment',{})
        if not isinstance(current,dict): raise ValueError('服务环境配置必须为对象。')
        if current.get('DB_NAME')!=databases[project]: raise ValueError('邮箱项目与数据库不一致。')
        current.update(env)
    return config


def escape_dollars(value):
    # Compose interpolates JSON string values too; preserve resolved secrets literally.
    if isinstance(value,str): return value.replace('$','$$')
    if isinstance(value,list): return [escape_dollars(v) for v in value]
    if isinstance(value,dict): return {k:escape_dollars(v) for k,v in value.items()}
    return value


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base',required=True);p.add_argument('--settings',required=True);p.add_argument('--output',required=True)
    args,command=p.parse_known_args()
    if not command: command=['ps']
    try:
        base=json.loads(Path(args.base).read_text())
        settings=json.loads(Path(args.settings).read_text())
        config=escape_dollars(render(base,settings))
        target=Path(args.output).resolve()
        fd,temp=tempfile.mkstemp(prefix='.mail-compose-',dir=target.parent)
        try:
            with os.fdopen(fd,'w') as stream: json.dump(config,stream,ensure_ascii=False,indent=2)
            os.replace(temp,target)
        finally:
            if os.path.exists(temp): os.unlink(temp)
        return subprocess.run(['docker','compose','-p',config['name'],'-f',str(target),*command]).returncode
    except (ValueError,KeyError,TypeError,OSError) as error:
        print('统一配置未应用，请检查配置文件；错误类型：'+type(error).__name__)
        return 1


if __name__=='__main__': raise SystemExit(main())
