"""Generate a private listener-only Compose file from the running production API."""
import argparse
import json
import os
import subprocess
import shlex
import re
from pathlib import Path


def management_script(info, overlay, env_file,expected_project='utide-mail-production'):
    labels=info['Config'].get('Labels') or {}
    if expected_project not in ('utide-mail-production','utide-mail-test') or labels.get('com.docker.compose.project')!=expected_project or labels.get('com.docker.compose.service')!='api':
        raise ValueError('来源容器不属于正式Compose项目的api服务。')
    working=labels.get('com.docker.compose.project.working_dir','')
    files=labels.get('com.docker.compose.project.config_files','').split(',')
    if not working.startswith('/') or not files or any(not f.startswith('/') for f in files):
        raise ValueError('缺少原始Compose绝对路径，停止。')
    args=['docker','compose','--env-file',env_file,'-p',expected_project]
    for file in dict.fromkeys(files+[overlay]): args+=['-f',file]
    return ('#!/bin/sh\nset -eu\ncd '+shlex.quote(working)+'\n'
            +'export '+('UTIDE_TEST_API_IMAGE' if expected_project=='utide-mail-test' else 'UTIDE_PRODUCTION_API_IMAGE')+'='+shlex.quote(info['Config']['Image'])+'\n'
            +'exec '+shlex.join(args)+' "$@"\n')


def compose_for(info, image, api_image=None,expected_database='utide_crm',require_admin=True):
    env=dict(v.split('=',1) for v in info['Config']['Env'] if '=' in v)
    if expected_database not in ('utide_crm','utide_test') or env.get('DB_NAME')!=expected_database:
        raise ValueError('来源API不是正式库utide_crm，停止。')
    if require_admin and (env.get('UTIDE_MAIL_SETUP_MODE')!='admin' or 'UTIDE_MAIL_MAX_USERS' not in env):
        raise ValueError('请先部署并核实管理员多人邮箱API。')
    # No model/provider/bridge credentials are required by the mailbox worker.
    worker_env={k:v for k,v in env.items() if k.startswith(('DB_','UTIDE_MAIL_','WECOM_MAIL_'))}
    mapping=json.loads(env.get('UTIDE_MAIL_ACCOUNTS_JSON','{}'))
    if not isinstance(mapping,dict): raise ValueError('邮箱映射无效。')
    for config in mapping.values():
        name=config.get('password_env') if isinstance(config,dict) else None
        if isinstance(name,str) and re.fullmatch(r'[A-Z][A-Z0-9_]*',name) and name in env:
            worker_env[name]=env[name]
    worker_env['PYTHON_DOTENV_DISABLED']='1'
    volumes={};mounts=[]
    for m in info['Mounts']:
        if m['Destination'] not in ('/app/.private','/app/data','/app/logs'): continue
        if m['Type']!='volume' or not m.get('Name') or not m.get('RW'):
            raise ValueError('正式存储不是可写命名卷，请人工核对。')
        key='production_'+m['Destination'].rsplit('/',1)[1].replace('.','')
        volumes[key]={'external':True,'name':m['Name']}
        mounts.append({'type':'volume','source':key,'target':m['Destination']})
    if not any(m['target']=='/app/.private' for m in mounts):
        raise ValueError('缺少正式私有绑定存储，停止。')
    actual=info['NetworkSettings']['Networks']
    if not actual: raise ValueError('正式API未连接网络，停止。')
    networks={f'net_{i}':{'external':True,'name':name} for i,name in enumerate(actual)}
    config={'services':{'mail-idle':{
        'image':image,'restart':'unless-stopped','init':True,
        'command':['python','-m','scripts.run_mail_idle','--apply'],
        'environment':worker_env,'volumes':mounts,'networks':list(networks),
        'stop_grace_period':'45s',
        'healthcheck':{'disable':True},
        'logging':{'driver':'json-file','options':{'max-size':'10m','max-file':'3'}}
    }},'volumes':volumes,'networks':networks}
    if api_image: config['services']['api']={'image':api_image}
    return config


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--api-container',default='utide-mail-production-api-1')
    p.add_argument('--image',required=True)
    p.add_argument('--api-image',help='Optional reviewed API image override in the same project')
    p.add_argument('--output',default='compose.mail-production-idle.json')
    p.add_argument('--manager-script',help='Generate a unified production Compose management command')
    p.add_argument('--env-file',default='/root/utide-intel/.env.mail-production')
    a=p.parse_args()
    raw=subprocess.check_output(['docker','inspect',a.api_container],text=True)
    info=json.loads(raw)[0]
    config=compose_for(info,a.image,a.api_image)
    manager=None
    if a.manager_script:
        manager=management_script(info,str(Path(a.output).resolve()),str(Path(a.env_file).resolve()))
        labels=info['Config']['Labels']
        required=labels['com.docker.compose.project.config_files'].split(',')+[a.env_file]
        if any(not Path(name).is_file() for name in required):
            raise ValueError('原Compose配置或正式env文件不存在，停止。')
        if Path(a.manager_script).exists(): raise ValueError('管理脚本已存在，请核对后使用新路径。')
    fd=os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    from scripts.manage_mail_stack import escape_dollars
    with os.fdopen(fd,'w') as stream: json.dump(escape_dollars(config),stream,indent=2)
    if manager:
        fd=os.open(a.manager_script,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o700)
        with os.fdopen(fd,'w') as stream: stream.write(manager)
    print('正式监听配置已生成；含数据库连接参数，请保存在服务器，不回传文件内容。')


if __name__=='__main__': main()
