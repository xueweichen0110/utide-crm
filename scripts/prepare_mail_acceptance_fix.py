"""Back up and select an acceptance image for one or both mail environments."""
import argparse
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import shutil
import subprocess

from scripts.mail_operations import paths,load_config


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project-root',default='/root/utide-intel')
    p.add_argument('--openclaw-config',default='/root/openclaw-data/openclaw.json')
    p.add_argument('--image-version',choices=('20261024-acceptance-v1','20261024-acceptance-v2','20261024-acceptance-v3','20261026-html-browserless-r1','20261026-html-browserless-r2','20261026-html-browserless-r3','20261027-company-research-r1'),
                   default='20261024-acceptance-v1')
    p.add_argument('--environment',choices=('all','test','production'),default='all')
    p.add_argument('--apply',action='store_true');p.add_argument('--backup-root')
    a=p.parse_args();root=Path(a.project_root).resolve();plan={};sources={}
    environments=('test','production') if a.environment=='all' else (a.environment,)
    for environment in environments:
        location=paths(root,environment);load_config(location,environment)
        sources[location['images']]=location['images'].read_bytes()
        old=json.loads(sources[location['images']]);new=json.loads(json.dumps(old))
        for service,kind in (('api','api'),('mail-idle','idle')):
            image=f'utide-mail-{kind}:{a.image_version}-{environment}'
            current=old['services'][service]['image']
            allowed=(image,f'utide-mail-{kind}:20261024-v5-r1-{environment}',
                               f'utide-mail-{kind}:20261024-acceptance-v1-{environment}',
                               f'utide-mail-{kind}:20261024-acceptance-v2-{environment}',
                               f'utide-mail-{kind}:20261026-html-draft-r1-{environment}',
                               f'utide-mail-{kind}:20261026-html-browserless-r3-{environment}')
            if current not in allowed:
                raise SystemExit('Unknown active image override; stopped without changes')
            probe=subprocess.run(['docker','image','inspect','--format','{{.Id}}',image],capture_output=True,text=True,timeout=15)
            if probe.returncode:raise SystemExit('Build all four acceptance images first; stopped')
            new['services'][service]['image']=image
        if new!=old:plan[location['images']]=json.dumps(new,indent=2).encode()
    if not a.image_version.startswith(('20261026-html-browserless-','20261027-company-research-')):
        target=Path(a.openclaw_config)
        if target.is_symlink():raise SystemExit('Symlink config rejected')
        target=target.resolve();current=target.read_bytes();sources[target]=current;config=json.loads(current)
        plugin=config.get('plugins',{}).get('entries',{}).get('utide-crm-tools')
        if not isinstance(plugin,dict):raise SystemExit('CRM plugin configuration missing')
        configured=plugin.setdefault('config',{})
        old_agents=configured.get('batchResearchGuardAgents',[])
        expected=['wecom-crm','wecom-crm-production']
        if any(x not in expected for x in old_agents):raise SystemExit('Unknown guarded Agent list; stopped')
        if old_agents!=expected:
            configured['batchResearchGuardAgents']=expected
            plan[target]=json.dumps(config,ensure_ascii=False,indent=2).encode()
    if not plan:print('Selected environment(s) already use the requested image; no changes');return
    originals={path:sources[path] for path in plan}
    if not a.apply:print('Selected stack(s) and images checked; preview only, no changes');return
    if not a.backup_root:raise SystemExit('--backup-root required')
    backup=Path(a.backup_root)/('mail-acceptance-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir(parents=True,mode=0o700)
    for i,path in enumerate(plan):
        if path.is_symlink() or path.read_bytes()!=originals[path]:raise SystemExit('Source changed; stopped')
        folder=backup/str(i);folder.mkdir(mode=0o700)
        shutil.copy2(path,folder/path.name);os.chmod(folder/path.name,0o600)
    for path,data in plan.items():
        temp=path.with_name(path.name+'.acceptance.tmp')
        fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as stream:stream.write(data)
        os.replace(temp,path)
    print('Selected image override(s) updated; no services restarted. Backup: '+str(backup))


if __name__=='__main__':main()
