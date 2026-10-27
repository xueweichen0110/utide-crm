"""Repeatable dual-stack release switching; default is a non-mutating preflight.

Run after building/testing all four images and pausing both robots. No migrations,
credential changes, mail sends or automatic rollback. Uses the release's reviewed installers.
"""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import time

CHANNEL='/root/openclaw-data/npm/projects/wecom-wecom-openclaw-plugin-18f843d908__openclaw-generation__g-7568b6c00499b705/node_modules/@wecom/wecom-openclaw-plugin'
STACKS=('mail-tools-v2-test-r2','mail-tools-v2-production')


def run(command,**kwargs):
    return subprocess.run(command,check=True,timeout=180,**kwargs)


def validate_release(root):
    metadata=json.loads((root/'RELEASE.json').read_text(encoding='utf-8'))
    version=metadata.get('plugin','')
    if not isinstance(version,str) or not re.fullmatch(r'\d+\.\d+\.\d+',version):raise ValueError('Release plugin version is not explicit')
    for line in (root/'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        digest,name=line.split('  ',1);path=root/name
        if path.is_symlink() or not path.resolve().is_relative_to(root):raise ValueError('Unsafe manifest path')
        if hashlib.sha256(path.read_bytes()).hexdigest()!=digest:raise ValueError('Release checksum mismatch: '+name)
    archive=root/'plugin'/f'openclaw-plugin-utide-crm-tools-{version}.tgz'
    with tarfile.open(archive) as package:
        if json.load(package.extractfile('package/package.json'))['version']!=version:raise ValueError('Plugin version mismatch')
    return version


def backup(args):
    state=Path(args.state_root).resolve();project=Path(args.project_root).resolve()
    channel=Path(args.channel_dir).resolve()
    if not channel.is_relative_to(state):raise ValueError('Channel outside state root; check deployment paths')
    selected=[state/'openclaw.json',state/'extensions/utide-crm-tools',channel,
              state/'workspace/wecom-crm',state/'workspace/wecom-crm-production']
    selected += [project/('.env.mail-'+env) for env in ('test','production')]
    selected += [project/'.private'/stack/name for stack in STACKS
                 for name in ('compose.managed.json','compose.v5-r1.images.json')]
    if any(not p.exists() or p.is_symlink() for p in selected):raise ValueError('Required backup source missing or symlinked')
    folder=Path(args.backup_root)/('release-before-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    folder.mkdir(parents=True,mode=0o700)
    with tarfile.open(folder/'before.tar.gz','x:gz',dereference=False) as archive:
        for p in selected:
            parent=state if p.is_relative_to(state) else project
            archive.add(p,arcname=('openclaw/' if parent==state else 'project/')+p.relative_to(parent).as_posix())
    os.chmod(folder/'before.tar.gz',0o600)
    print('Backup: '+str(folder),flush=True)


def wait_healthy(container):
    print('Waiting for healthy: '+container,flush=True)
    for _ in range(45):
        result=run(['docker','inspect','--format','{{if .State.Health}}{{.State.Health.Status}}{{end}}',container],capture_output=True,text=True)
        if result.stdout.strip()=='healthy':return
        time.sleep(2)
    raise RuntimeError('Health check not ready: '+container)


def execute(args,runner=run):
    root=Path(args.release_dir).resolve();version=validate_release(root)
    def call(command,**kwargs):return runner(command,cwd=root,**kwargs)
    channel=['python3','-m','modules.wecom_entry.tools.patch_channel','--plugin-dir',args.channel_dir,'--node-container','openclaw_20260312']
    skills=[['python3','-m','modules.wecom_entry.tools.install_mail_skills','--workspace',str(Path(args.state_root)/'workspace'/agent)]
            for agent in ('wecom-crm','wecom-crm-production')]
    prepare=['python3','-m','scripts.prepare_mail_acceptance_fix','--project-root',args.project_root,
             '--openclaw-config',str(Path(args.state_root)/'openclaw.json'),'--image-version',args.image_version]
    print('Preflight: checksums, channel, both workspaces and four images',flush=True)
    for command in [channel,*skills,prepare]:call(command)
    if not args.apply:
        print('Preview passed; nothing installed or restarted. Use --apply after pausing both robots.');return
    backup(args)
    for command in [channel,*skills]:call(command+['--apply','--backup-root',args.backup_root])
    source=str(root/'plugin'/f'openclaw-plugin-utide-crm-tools-{version}.tgz')
    destination=f'/tmp/utide-crm-tools-{version}.tgz'
    call(['docker','cp',source,'openclaw_20260312:'+destination])
    call(['docker','exec','openclaw_20260312','openclaw','plugins','install',destination,'--force','--accept-capabilities'])
    installed=call(['docker','exec','openclaw_20260312','node','-e',
                   "process.stdout.write(require('/root/.openclaw/extensions/utide-crm-tools/package.json').version)"],capture_output=True,text=True)
    if installed.stdout.strip()!=version:raise RuntimeError('Plugin was not updated; stopped before backend switching')
    call(prepare+['--apply','--backup-root',args.backup_root])
    call(['docker','exec','openclaw_20260312','openclaw','config','validate','--json'])
    for stack in STACKS:call([str(Path(args.project_root)/'.private'/stack/'mail-stack.sh'),'up'])
    call(['docker','restart','openclaw_20260312'])
    for container in ('utide-mail-test-api-1','utide-mail-production-api-1','openclaw_20260312'):wait_healthy(container)
    for stack in STACKS:
        script=str(Path(args.project_root)/'.private'/stack/'mail-stack.sh')
        call([script,'status']);call([script,'logs','--service','mail-idle','--tail','20'])
    call(['docker','exec','openclaw_20260312','openclaw','plugins','info','utide-crm-tools'])
    channel_status=call(['docker','exec','openclaw_20260312','openclaw','channels','status','--json'],capture_output=True,text=True)
    print(channel_status.stdout,flush=True)
    accounts=json.loads(channel_status.stdout).get('channelAccounts',{}).get('wecom',[])
    for account_id in ('default','production'):
        account=next((a for a in accounts if a.get('accountId')==account_id),{})
        if not account.get('running') or account.get('lastError'):raise RuntimeError('Channel not ready: '+account_id)
    print('Deployment switched and infrastructure checks passed. Real mailbox merge acceptance is still required.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-dir',required=True);parser.add_argument('--image-version',required=True)
    parser.add_argument('--channel-dir',default=CHANNEL);parser.add_argument('--state-root',default='/root/openclaw-data')
    parser.add_argument('--project-root',default='/root/utide-intel');parser.add_argument('--backup-root',default='/root/utide-mail-backups')
    parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    os.umask(0o077)
    try:execute(args)
    except (ValueError,OSError,RuntimeError,subprocess.SubprocessError,KeyError,tarfile.TarError) as error:
        print('Deployment stopped: '+type(error).__name__+'. Preserve outputs and inspect the interrupted step; no automatic rollback.',flush=True)
        raise SystemExit(1) from None


if __name__=='__main__':main()
