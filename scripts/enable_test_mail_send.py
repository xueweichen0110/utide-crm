"""Enable only the test API send flag; preview first, never sends or restarts."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

FLAG='UTIDE_MAIL_SEND_ENABLED'
STACK=Path('/root/utide-intel/.private/mail-tools-v2-test-r2')
ENV=Path('/root/utide-intel/.env.mail-test')
IMAGE='utide-mail-api:20261113-edit-diag-r1-test'


def updated(config):
    result=copy.deepcopy(config)
    service=result['services']['api']
    env=service.setdefault('environment',{})
    if isinstance(env,dict):env[FLAG]='1'
    elif isinstance(env,list) and all(isinstance(item,str) for item in env):
        positions=[i for i,item in enumerate(env) if item.split('=',1)[0]==FLAG]
        if len(positions)>1:raise ValueError('Duplicate switch')
        if positions:env[positions[0]]=FLAG+'=1'
        else:env.append(FLAG+'=1')
    else:raise ValueError('Unsupported environment structure')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    managed=STACK/'compose.managed.json';images=STACK/'compose.v5-r1.images.json'
    for p in (managed,images,ENV):
        if p.is_symlink() or not p.is_file():raise ValueError('Unsafe or missing configuration')
    original={p:p.read_bytes() for p in (managed,images,ENV)}
    running=subprocess.check_output(['docker','inspect','--format','{{.Config.Image}}','utide-mail-test-api-1'],text=True).strip()
    if running!=IMAGE:raise ValueError('Unexpected test image; stopped')
    if json.loads(original[images])['services']['api']['image']!=IMAGE:raise ValueError('Configured image differs; stopped')
    config=updated(json.loads(original[managed]))
    candidate=(json.dumps(config,ensure_ascii=False,indent=2)+'\n').encode()
    with tempfile.NamedTemporaryFile(dir=STACK,suffix='.send-preview.json') as temp:
        temp.write(candidate);temp.flush()
        # Prevent inherited compose variables from changing the selected stack.
        env=dict(os.environ)
        for key in list(env):
            if key.startswith('COMPOSE_') or key==FLAG:env.pop(key,None)
        command=['docker','compose','--env-file',str(ENV),'-p','utide-mail-test',
                 '-f',temp.name,'-f',str(images),'config','--format','json']
        check=subprocess.run(command,env=env,capture_output=True,text=True,timeout=30)
        if check.returncode:raise ValueError('Compose preview failed; no configuration changed')
        rendered=json.loads(check.stdout)
        for service in ('api','mail-idle'):
            if rendered['services'][service]['environment'].get('DB_NAME')!='utide_test':
                raise ValueError('Wrong database; stopped')
        if rendered['services']['api']['environment'].get(FLAG)!='1':raise ValueError('Send flag not effective')
        if rendered['services']['api']['image']!=IMAGE:raise ValueError('Image would change; stopped')
    if not args.apply:
        print('Preview passed: test API send_enabled=1; image unchanged; no changes.')
        return
    if any(p.read_bytes()!=data for p,data in original.items()):raise ValueError('Configuration changed during preview')
    if config==json.loads(original[managed]):
        print('Already configured; no changes. Recreate test API if runtime flag is still disabled.')
        return
    backup=Path('/root/utide-mail-backups')/('test-send-flag-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir(parents=True,mode=0o700)
    target=backup/'compose.managed.json';target.write_bytes(original[managed]);target.chmod(0o600)
    receipt={'configuration_sha256':hashlib.sha256(original[managed]).hexdigest(),'image':IMAGE}
    (backup/'receipt.json').write_text(json.dumps(receipt))
    with tempfile.NamedTemporaryFile(dir=STACK,delete=False) as temp:
        temp.write(candidate);temp.flush();os.fchmod(temp.fileno(),managed.stat().st_mode & 0o777)
        temporary=Path(temp.name)
    temporary.replace(managed)
    print('Test API switch enabled; services not restarted. Backup: '+str(backup))


if __name__=='__main__':
    try:main()
    except Exception as error:
        # Configuration and provider stderr can contain secrets; never print them.
        print('Stopped; no services restarted. Diagnostic type: '+type(error).__name__)
        raise SystemExit(1)
