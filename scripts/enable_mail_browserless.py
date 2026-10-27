"""Safely add the existing Browserless network and credentials to one mail API stack."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from scripts.mail_operations import compose_environment, paths, validate


def _environment_keys(value):
    if isinstance(value, dict):
        if not all(isinstance(key, str) for key in value):
            raise ValueError('Invalid service environment')
        return set(value)
    if isinstance(value, list):
        keys=[]
        for item in value:
            if not isinstance(item, str) or not item:
                raise ValueError('Invalid service environment')
            key=item.split('=',1)[0]
            if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',key):
                raise ValueError('Invalid service environment')
            keys.append(key)
        if len(keys)!=len(set(keys)):
            raise ValueError('Duplicate service environment key')
        return set(keys)
    raise ValueError('Unsupported service environment structure')


def _set_environment(service, key, value):
    environment=service.setdefault('environment',{})
    keys=_environment_keys(environment)
    if key in keys:
        current=environment[key] if isinstance(environment,dict) else next(
            item.split('=',1)[1] if '=' in item else None
            for item in environment if item.split('=',1)[0]==key)
        if current!=value:
            raise ValueError('Conflicting Browserless environment setting')
        return
    if isinstance(environment,dict):
        environment[key]=value
    else:
        environment.append(key+'='+value)


def _network_names(value):
    if isinstance(value,dict):
        if not all(isinstance(key,str) for key in value):
            raise ValueError('Invalid service networks')
        return set(value)
    if isinstance(value,list):
        if not all(isinstance(name,str) and name for name in value):
            raise ValueError('Invalid service networks')
        if len(value)!=len(set(value)):
            raise ValueError('Duplicate service network')
        return set(value)
    raise ValueError('Unsupported service network structure')


def _add_network(service, name):
    networks=service.setdefault('networks',{})
    names=_network_names(networks)
    if name in names:
        if isinstance(networks,dict) and networks[name]!={}: 
            raise ValueError('Conflicting service network attachment')
        return
    if isinstance(networks,dict):
        networks[name]={}
    else:
        networks.append(name)


def updated_managed(config, environment):
    if not isinstance(config,dict):
        raise ValueError('Unsupported managed Compose structure')
    out=json.loads(json.dumps(config))
    if out.get('name') != 'utide-mail-' + environment:
        raise ValueError('Compose project mismatch')
    services=out.get('services',{})
    if not isinstance(services,dict):
        raise ValueError('Unsupported managed Compose structure')
    api=services.get('api');idle=services.get('mail-idle')
    networks=out.get('networks')
    if not isinstance(api,dict) or not isinstance(idle,dict) or not isinstance(networks,dict):
        raise ValueError('Unsupported managed Compose structure')
    idle_env=idle.get('environment',{})
    idle_networks=idle.get('networks',{})
    idle_keys=_environment_keys(idle_env)
    idle_network_names=_network_names(idle_networks)
    expected={'external':True,'name':'utide-browser-net'}
    if 'browserless' in networks and networks['browserless']!=expected:
        raise ValueError('Conflicting browserless network definition')
    if 'browserless' in idle_network_names or any(k.startswith('BROWSERLESS_') for k in idle_keys):
        raise ValueError('mail-idle must not receive Browserless access')
    out['networks']['browserless']=expected
    _add_network(api,'browserless')
    _set_environment(api,'BROWSERLESS_URL','${BROWSERLESS_URL}')
    _set_environment(api,'BROWSERLESS_TOKEN','${BROWSERLESS_TOKEN}')
    return out


def env_keys(path):
    values={}
    for line in path.read_text(encoding='utf-8').splitlines():
        match=re.match(r'^\s*(?:export\s+)?(BROWSERLESS_URL|BROWSERLESS_TOKEN)\s*=\s*(.*?)\s*$',line)
        if match:
            key=match.group(1)
            if key in values:raise ValueError('Duplicate Browserless environment setting')
            values[key]=match.group(2).strip('"\'')
    return values


def check_browserless_service():
    subprocess.run(['docker','network','inspect','utide-browser-net'],check=True,
        capture_output=True,text=True,timeout=15)
    result=subprocess.run(['docker','inspect','utide-browser'],check=True,
        capture_output=True,text=True,timeout=15)
    container=json.loads(result.stdout)[0]
    if 'utide-browser-net' not in container.get('NetworkSettings',{}).get('Networks',{}):
        raise ValueError('utide-browser is not connected to utide-browser-net')
    for bindings in (container.get('NetworkSettings',{}).get('Ports') or {}).values():
        for binding in bindings or []:
            if binding.get('HostIp') in ('0.0.0.0','::'):
                raise ValueError('Browserless must not be exposed on a public host port')


def validate_candidate(location, environment, candidate):
    project='utide-mail-'+environment
    command=['docker','compose','--env-file',str(location['env']),'-p',project,
        '-f',str(candidate),'-f',str(location['images']),'config','--format','json']
    result=subprocess.run(command,cwd=location['directory'],env=compose_environment(location['env']),
        capture_output=True,text=True,timeout=30)
    if result.returncode:raise ValueError('Compose preflight failed; output suppressed')
    config=validate(json.loads(result.stdout),environment)
    api_env=config['services']['api'].get('environment',{})
    idle_env=config['services']['mail-idle'].get('environment',{})
    if not api_env.get('BROWSERLESS_TOKEN') or api_env.get('BROWSERLESS_URL')!='http://utide-browser:3000':
        raise ValueError('Browserless API environment is incomplete')
    if any(key.startswith('BROWSERLESS_') for key in idle_env):
        raise ValueError('mail-idle must not receive Browserless credentials')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--environment',choices=('test','production'),required=True)
    parser.add_argument('--project-root',default='/root/utide-intel')
    parser.add_argument('--apply',action='store_true');parser.add_argument('--backup-root')
    args=parser.parse_args(argv)
    try:
        location=paths(args.project_root,args.environment)
        for key in ('managed','images','env'):
            if not location[key].is_file() or location[key].is_symlink():raise ValueError('Stack config missing or unsafe')
        creds=env_keys(location['env'])
        if creds.get('BROWSERLESS_URL')!='http://utide-browser:3000' or not creds.get('BROWSERLESS_TOKEN'):
            raise ValueError('Env file must define the Browserless URL and non-empty token; values are not displayed')
        check_browserless_service()
        original=location['managed'].read_bytes()
        changed=updated_managed(json.loads(original),args.environment)
        with tempfile.NamedTemporaryFile('w',encoding='utf-8',suffix='.json',dir=location['directory'],delete=False) as temp:
            candidate=Path(temp.name);json.dump(changed,temp,indent=2)
        try:validate_candidate(location,args.environment,candidate)
        finally:candidate.unlink(missing_ok=True)
        if changed==json.loads(original):
            print('Browserless Compose configuration is already enabled; no changes.')
            return 0
        if not args.apply:
            print('Preflight passed; preview only. API will receive Browserless access; mail-idle will not.')
            return 0
        if not args.backup_root:raise ValueError('--backup-root is required with --apply')
        source=location['managed']
        backup=Path(args.backup_root)/('browserless-compose-'+args.environment+'-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
        backup.mkdir(parents=True,mode=0o700)
        shutil.copy2(source,backup/source.name);os.chmod(backup/source.name,0o600)
        temp=source.with_name(source.name+'.browserless.tmp')
        fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w',encoding='utf-8') as stream:json.dump(changed,stream,indent=2)
        os.replace(temp,source)
        print('Browserless Compose updated for '+args.environment+'; services not restarted. Backup: '+str(backup))
        return 0
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError,json.JSONDecodeError):
        print('Browserless setup stopped; no secret values displayed. Check environment, Docker network and Compose files.')
        return 1


if __name__=='__main__':raise SystemExit(main())
