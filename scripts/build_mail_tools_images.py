"""Build and offline-test both mailbox environments; never replaces running containers."""
import argparse
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
RELEASE='20261022-tools-v2'
TESTS=['tests.test_mail_future_sync','tests.test_manage_mail_sync','tests.test_mail_pilot',
       'tests.test_mail_pilot_api','tests.test_mail_standalone','tests.test_mail_terminal_binding',
       'tests.test_mail_user_limit','tests.test_mail_batch','tests.test_mail_batch_api',
       'tests.test_mail_batch_store','tests.test_mail_batch_xlsx','tests.test_mail_batch_preview',
       'tests.test_shared_mail_settings','tests.test_prepare_mail_stack']


def build(environment):
    container=f'utide-mail-{environment}-api-1'
    info=json.loads(subprocess.check_output(['docker','inspect',container],text=True))[0]
    labels=info['Config'].get('Labels') or {}
    env=dict(v.split('=',1) for v in info['Config']['Env'] if '=' in v)
    expected='utide_crm' if environment=='production' else 'utide_test'
    if labels.get('com.docker.compose.project')!=f'utide-mail-{environment}' or labels.get('com.docker.compose.service')!='api' or env.get('DB_NAME')!=expected:
        raise ValueError('API所属项目或数据库不符合目标环境，停止。')
    image_id=info['Image']
    base=f'utide-mail-api:tools-v2-base-{environment}-'+image_id.removeprefix('sha256:')
    api=f'utide-mail-api:{RELEASE}-{environment}'
    idle=f'utide-mail-idle:{RELEASE}-{environment}'
    subprocess.run(['docker','tag',image_id,base],check=True)
    subprocess.run(['docker','build','--pull=false','--build-arg',f'API_IMAGE={base}',
                    '-f','Dockerfile.api','-t',api,'.'],cwd=ROOT,check=True)
    test=['docker','run','--rm','--network','none','--entrypoint','python',
          '-e','PYTHON_DOTENV_DISABLED=1','-e','UTIDE_ALLOW_DB_TESTS=0']
    subprocess.run([*test,api,'-m','unittest',*TESTS],check=True)
    subprocess.run(['docker','build','--pull=false','--build-arg',f'API_IMAGE={api}',
                    '-f','Dockerfile.mail-idle','-t',idle,'.'],cwd=ROOT,check=True)
    subprocess.run([*test,idle,'-m','unittest','tests.test_mail_idle','tests.test_production_mail_idle'],check=True)
    print(environment+'镜像构建和离线测试完成；未修改运行容器。',flush=True)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--environment',choices=['production','test','both'],default='both')
    p.add_argument('--apply',action='store_true')
    a=p.parse_args(argv)
    if not a.apply:
        print('仅预览：分别以各自运行API为基底构建并测试同一邮箱代码；加--apply才构建，不切换服务。')
        return 0
    try:
        for environment in (['production','test'] if a.environment=='both' else [a.environment]): build(environment)
        return 0
    except (ValueError,KeyError,OSError,subprocess.CalledProcessError) as error:
        print('构建未全部完成，请停止切换；错误类型：'+type(error).__name__)
        return 1


if __name__=='__main__': raise SystemExit(main())
