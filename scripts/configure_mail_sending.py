"""Select tested SMTP images and API-only send switch; preview by default."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from scripts.mail_operations import paths,load_config,validate,compose_environment

VERSION='20261030-smtp-r1'
FLAG='UTIDE_MAIL_SEND_ENABLED'

def updated_managed(config):
    out=json.loads(json.dumps(config));api=out['services']['api'];idle=out['services']['mail-idle']
    def keys(value):
        if isinstance(value,dict):return set(value)
        if isinstance(value,list) and all(isinstance(item,str) for item in value):
            names=[item.split('=',1)[0] for item in value]
            if len(names)!=len(set(names)):raise ValueError('Duplicate service environment key')
            return set(names)
        raise ValueError('Unsupported environment structure')
    if FLAG in keys(idle.get('environment',{})):raise ValueError('Listener must not receive send switch')
    env=api.setdefault('environment',{})
    if FLAG in keys(env):
        value=env[FLAG] if isinstance(env,dict) else next(item.split('=',1)[1] for item in env if item.startswith(FLAG+'='))
        if value!='${'+FLAG+'}':raise ValueError('Unknown managed send flag; unchanged')
    elif isinstance(env,dict):env[FLAG]='${'+FLAG+'}'
    else:env.append(FLAG+'=${'+FLAG+'}')
    interval='UTIDE_MAIL_SEND_INTERVAL_SECONDS'
    if interval not in keys(env):
        if isinstance(env,dict):env[interval]='${UTIDE_MAIL_SEND_INTERVAL_SECONDS:-2}'
        else:env.append(interval+'=${UTIDE_MAIL_SEND_INTERVAL_SECONDS:-2}')
    return out

def updated_env(text,enabled):
    if enabled not in ('0','1'):raise ValueError('Invalid switch')
    pattern=re.compile(r'^[ \t]*(?:export[ \t]+)?'+FLAG+r'[ \t]*=.*$',re.M)
    matches=list(pattern.finditer(text))
    if len(matches)>1:raise ValueError('Duplicate send flag')
    line=FLAG+'='+enabled
    if matches:return pattern.sub(line,text,count=1)
    return text+('' if not text or text.endswith('\n') else '\n')+line+'\n'

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--environment',required=True,choices=('test','production'))
    p.add_argument('--enabled',choices=('0','1'),default='0')
    p.add_argument('--project-root',default='/root/utide-intel')
    p.add_argument('--apply',action='store_true');p.add_argument('--backup-root',default='/root/utide-mail-backups')
    a=p.parse_args();loc=paths(a.project_root,a.environment)
    try:
        for key in ('managed','images','env'):
            if loc[key].is_symlink() or not loc[key].is_file():raise ValueError('Unsafe or missing stack file')
        load_config(loc,a.environment)
        originals={key:loc[key].read_bytes() for key in ('managed','images','env')}
        managed=updated_managed(json.loads(originals['managed']))
        images=json.loads(originals['images']);images=json.loads(json.dumps(images))
        for service,kind in (('api','api'),('mail-idle','idle')):
            target=f'utide-mail-{kind}:{VERSION}-{a.environment}'
            allowed=(target,f'utide-mail-{kind}:20261027-company-research-r1-{a.environment}')
            if images['services'][service]['image'] not in allowed:raise ValueError('Unknown active image; unchanged')
            subprocess.run(['docker','image','inspect',target],capture_output=True,check=True,timeout=15)
            images['services'][service]['image']=target
        env=updated_env(originals['env'].decode('utf-8'),a.enabled)
        values={'managed':json.dumps(managed,indent=2).encode(),'images':json.dumps(images,indent=2).encode(),'env':env.encode()}
        # Render using private candidate files; do not display expanded credentials.
        with tempfile.TemporaryDirectory(prefix='.smtp-preflight-',dir=loc['directory']) as directory:
            candidates={key:Path(directory)/key for key in values}
            for key,path in candidates.items():path.write_bytes(values[key]);os.chmod(path,0o600)
            command=['docker','compose','--project-directory',str(loc['directory']),'--env-file',str(candidates['env']),
                '-p','utide-mail-'+a.environment,'-f',str(candidates['managed']),'-f',str(candidates['images']),'config','--format','json']
            rendered=subprocess.run(command,env=compose_environment(candidates['env']),capture_output=True,text=True,timeout=30)
            if rendered.returncode:raise ValueError('Compose candidate invalid')
            config=validate(json.loads(rendered.stdout),a.environment)
            if config['services']['api']['environment'].get(FLAG)!=a.enabled:raise ValueError('Send switch not injected')
            interval=config['services']['api']['environment'].get('UTIDE_MAIL_SEND_INTERVAL_SECONDS','2')
            if not str(interval).isdigit() or not 1<=int(interval)<=60:raise ValueError('Send interval must be 1..60 seconds')
        changed={key:data for key,data in values.items() if data!=originals[key]}
        if not a.apply:print(f'{a.environment}: preview passed; send_enabled={a.enabled}; no services changed.');return
        if not changed:print('Same images and switch already configured; no changes.');return
        if any(loc[key].read_bytes()!=originals[key] for key in originals):raise ValueError('Source changed')
        backup=Path(a.backup_root)/('smtp-'+a.environment+'-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
        backup.mkdir(parents=True,mode=0o700)
        receipt={}
        for key in originals:
            shutil.copy2(loc[key],backup/key);os.chmod(backup/key,0o600)
            receipt[key]={'path':str(loc[key]),'before':hashlib.sha256(originals[key]).hexdigest(),
                'after':hashlib.sha256(values[key]).hexdigest()}
        (backup/'receipt.json').write_text(json.dumps(receipt,indent=2))
        try:
            for key,data in changed.items():
                temp=loc[key].with_name(loc[key].name+'.smtp.tmp')
                with temp.open('xb') as stream:stream.write(data)
                os.chmod(temp,0o600);temp.replace(loc[key])
        except Exception:
            for key in changed:loc[key].write_bytes(originals[key])
            raise
        print(f'{a.environment}: config updated; send_enabled={a.enabled}; no services restarted. Backup: {backup}')
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError):
        raise SystemExit('Stopped: baseline, image or Compose preflight failed. No secret values displayed.')

if __name__=='__main__':main()
