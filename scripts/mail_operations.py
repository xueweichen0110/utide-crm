"""Manage the current env + two-Compose mail stack without regenerating configuration."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

ENVIRONMENTS={'test':('mail-tools-v2-test-r2','utide_test'),
    'production':('mail-tools-v2-production','utide_crm')}
MODEL_KEYS=('ALI_IQS_API_KEY','KIMI_API_KEY','KIMI_BASE_URL','LEAD_SCREENING_MODEL')
BROWSERLESS_KEYS=('BROWSERLESS_URL','BROWSERLESS_TOKEN')


def paths(root,environment):
    directory=Path(root).resolve()/'.private'/ENVIRONMENTS[environment][0]
    return {'directory':directory,'env':Path(root).resolve()/('.env.mail-'+environment),
        'managed':directory/'compose.managed.json','images':directory/'compose.v5-r1.images.json'}


def compose_command(locations,environment):
    for key in ('env','managed','images'):
        if not locations[key].is_file():raise ValueError('Required configuration file missing: '+key)
    return ['docker','compose','--env-file',str(locations['env']),'-p','utide-mail-'+environment,
        '-f',str(locations['managed']),'-f',str(locations['images'])]


def compose_environment(envfile,current=None):
    env=dict(os.environ if current is None else current)
    for line in envfile.read_text(encoding='utf-8').splitlines():
        match=re.match(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=',line)
        if match:env.pop(match.group(1),None)
    for key in ('COMPOSE_FILE','COMPOSE_PROJECT_NAME','COMPOSE_PROFILES'):
        env.pop(key,None)
    return env


def validate(config,environment):
    if config.get('name')!='utide-mail-'+environment:raise ValueError('Project mismatch')
    for name in ('api','mail-idle'):
        service=config.get('services',{}).get(name)
        if not service:raise ValueError('API/listener definition missing')
        if service.get('environment',{}).get('DB_NAME')!=ENVIRONMENTS[environment][1]:
            raise ValueError('Database mismatch: '+name)
        image=service.get('image','')
        if not image or ('@sha256:' not in image and (':' not in image.rsplit('/',1)[-1] or image.endswith(':latest'))):
            raise ValueError('A fixed image is required: '+name)
    return config


def load_config(locations,environment):
    command=compose_command(locations,environment)
    process_env=compose_environment(locations['env'])
    result=subprocess.run(command+['config','--format','json'],cwd=locations['directory'],
        env=process_env,capture_output=True,text=True,timeout=30)
    if result.returncode:raise ValueError('Compose validation failed; raw configuration output suppressed')
    return validate(json.loads(result.stdout),environment),command,process_env


def action_args(action,service,tail):
    selected=['api','mail-idle'] if service=='all' else [service]
    if service not in ('all','api','mail-idle'):raise ValueError('Unknown service')
    if action=='up':return ['up','-d','--no-deps','--no-build','--pull','never',*selected]
    if action in ('restart','stop'):return [action,*selected]
    if action=='logs':return ['logs','--tail',str(tail),*selected]
    raise ValueError('Unsupported action')


def container_summary(info,service,config,environment):
    env=dict(value.split('=',1) for value in info.get('Config',{}).get('Env',[]) if '=' in value)
    state=info.get('State',{})
    expected=config['services'][service]
    return {'service':service,'container':info.get('Name','').lstrip('/'),
        'image':info.get('Config',{}).get('Image'),
        'image_matches':info.get('Config',{}).get('Image')==expected['image'],
        'database':env.get('DB_NAME'),'database_matches':env.get('DB_NAME')==ENVIRONMENTS[environment][1],
        'status':state.get('Status'),'restarting':state.get('Restarting',False),
        'restart_count':info.get('RestartCount',0),'health':state.get('Health',{}).get('Status','not_configured'),
        'api_configuration':{key:bool(env.get(key,'').strip()) for key in MODEL_KEYS} if service=='api' else None,
        'browserless_configuration':{key.removeprefix('BROWSERLESS_').lower():bool(env.get(key,'').strip())
            for key in BROWSERLESS_KEYS} if service=='api' else None}


def status(config,environment):
    summaries=[]
    for service in ('api','mail-idle'):
        name='utide-mail-'+environment+'-'+service+'-1'
        result=subprocess.run(['docker','inspect',name],capture_output=True,text=True,timeout=20)
        if result.returncode:
            summaries.append({'service':service,'container':name,'status':'unavailable'})
        else:summaries.append(container_summary(json.loads(result.stdout)[0],service,config,environment))
    print(json.dumps({'environment':environment,'services':summaries,
        'note':'Listener process running does not prove each mailbox is connected; inspect listening/sync logs.'},ensure_ascii=False,indent=2))
    return 0 if all(s.get('status')=='running' and not s.get('restarting') and
        s.get('image_matches') and s.get('database_matches') and
        s.get('health') in ('healthy','not_configured') for s in summaries) else 1


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--environment',choices=ENVIRONMENTS,required=True)
    parser.add_argument('--project-root',default='/root/utide-intel')
    parser.add_argument('action',choices=['check','status','logs','up','restart','stop'])
    parser.add_argument('--service',choices=['all','api','mail-idle'],default='all')
    parser.add_argument('--tail',type=int,default=40)
    args=parser.parse_args(argv)
    try:
        if not 1<=args.tail<=500:raise ValueError('Tail must be 1..500')
        locations=paths(args.project_root,args.environment)
        config,command,process_env=load_config(locations,args.environment)
        if args.action=='check':
            print(json.dumps({'environment':args.environment,'configuration':'valid',
                'api_configuration':{key:bool(config['services']['api'].get('environment',{}).get(key,'')) for key in MODEL_KEYS},
                'browserless_configuration':{key.removeprefix('BROWSERLESS_').lower():
                    bool(config['services']['api'].get('environment',{}).get(key,'')) for key in BROWSERLESS_KEYS}}))
            return 0
        if args.action=='status':return status(config,args.environment)
        if args.action=='restart':print('Restart reuses existing container environment; use up after env changes.',flush=True)
        return subprocess.run(command+action_args(args.action,args.service,args.tail),
            cwd=locations['directory'],env=process_env).returncode
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError):
        print('Operation stopped: configuration, environment or Docker check failed. No secrets printed.')
        return 1


if __name__=='__main__':raise SystemExit(main())
