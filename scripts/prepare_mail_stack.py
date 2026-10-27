"""Consolidate resolved Compose config once, leaving existing deployment files intact."""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
from scripts.prepare_production_mail_idle import compose_for,management_script
from scripts.manage_mail_stack import MAIL_KEYS,shared_environment


def private_write(path,data,mode=0o600):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,mode)
    with os.fdopen(fd,'w') as stream: stream.write(data)


def verify_separate_private_storage(info,peer):
    def private(value):
        matches=[m for m in value['Mounts'] if m['Destination']=='/app/.private']
        if len(matches)!=1: raise ValueError('无法核对环境私有存储。')
        return matches[0].get('Name') or matches[0].get('Source')
    left,right=private(info),private(peer)
    if not left or not right or left==right:
        raise ValueError('正式和测试绑定存储不可共用，停止。')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--environment',choices=['production','test'],required=True)
    p.add_argument('--api-container')
    p.add_argument('--api-image',required=True);p.add_argument('--idle-image',required=True)
    p.add_argument('--env-file')
    p.add_argument('--output-dir',required=True)
    a=p.parse_args()
    try:
        project='utide-mail-'+a.environment
        database='utide_crm' if a.environment=='production' else 'utide_test'
        container=a.api_container or project+'-api-1'
        info=json.loads(subprocess.check_output(['docker','inspect',container],text=True))[0]
        peer_name='utide-mail-'+('test' if a.environment=='production' else 'production')+'-api-1'
        peer=json.loads(subprocess.check_output(['docker','inspect',peer_name],text=True,stderr=subprocess.PIPE))[0]
        verify_separate_private_storage(info,peer)
        labels=info['Config'].get('Labels') or {}
        env_file=a.env_file or str(Path(labels.get('com.docker.compose.project.working_dir','/root/utide-intel'))/('.env.mail-'+a.environment))
        directory=Path(a.output_dir).resolve()
        if directory.exists(): raise ValueError('输出目录已存在，请使用新的独立目录。')
        management_script(info,str(directory/'bootstrap.json'),str(Path(env_file).resolve()),project)
        overlay=compose_for(info,a.idle_image,a.api_image,expected_database=database,require_admin=False)
        env=dict(v.split('=',1) for v in info['Config']['Env'] if '=' in v)
        mapping=subprocess.check_output(['docker','exec',container,'python','-c',
            'import json; from app.mail.accounts import account_configs; print(json.dumps(account_configs()))'],text=True)
        settings={'max_users':int(env.get('UTIDE_MAIL_MAX_USERS','2')),'setup_mode':'admin',
                  'users':[v.strip() for v in env.get('UTIDE_MAIL_PILOT_USERS','').split(',') if v.strip()],
                  'accounts':json.loads(mapping)}
        shared_environment(settings)
        files=labels['com.docker.compose.project.config_files'].split(',')
        if any(not Path(f).is_file() for f in files+[env_file]): raise ValueError('原部署文件不完整。')
        directory.mkdir(mode=0o700,parents=True,exist_ok=False)
        bootstrap=directory/'bootstrap.json'
        from scripts.manage_mail_stack import escape_dollars
        private_write(bootstrap,json.dumps(escape_dollars(overlay)))
        command=['docker','compose','--env-file',str(Path(env_file).resolve()),'-p',project]
        for f in files+[str(bootstrap)]: command+=['-f',f]
        command+=['config','--format','json']
        process_env=dict(os.environ)
        process_env['UTIDE_PRODUCTION_API_IMAGE' if a.environment=='production' else 'UTIDE_TEST_API_IMAGE']=info['Config']['Image']
        raw=subprocess.check_output(command,text=True,env=process_env,stderr=subprocess.PIPE)
        base=json.loads(raw)
        base['name']=project
        # Listener is a fresh worker definition, not an inherited API/test profile.
        # This avoids duplicate physical networks, ports or old profile settings.
        base['services']['mail-idle']=overlay['services']['mail-idle']
        # Compose can discard unused definitions while resolving inherited services.
        # Restore the definitions referenced by the fresh listener above.
        for kind in ('networks','volumes'):
            base.setdefault(kind,{}).update(overlay[kind])
        for service in ('api','mail-idle'):
            for key in MAIL_KEYS: base['services'][service].setdefault('environment',{}).pop(key,None)
        private_write(directory/'compose.base.json',json.dumps(base,indent=2))
        private_write(directory/'mail-settings.json',json.dumps(settings,ensure_ascii=False,indent=2))
        runner=Path(__file__).resolve().with_name('manage_mail_stack.py')
        wrapper=['python3',str(runner),'--base',str(directory/'compose.base.json'),
                 '--settings',str(directory/'mail-settings.json'),'--output',str(directory/'compose.runtime.json')]
        private_write(directory/'mail-stack.sh','#!/bin/sh\nset -eu\nexec '+shlex.join(wrapper)+' "$@"\n',0o700)
        bootstrap.unlink()
        print('统一配置已准备，未重建任何容器。只维护mail-settings.json；文件留在服务器，不回传配置内容。')
    except Exception as error:
        print('准备未完成，现有服务未修改。错误类型：'+type(error).__name__)
        return 1
    return 0


if __name__=='__main__': raise SystemExit(main())
