"""Back up the exact installed client before upgrade; never displays credentials."""
import argparse
from datetime import datetime,timezone
import hashlib
import io
import json
import os
from pathlib import Path
import shlex
import tarfile

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--plugin-dir',required=True)
    p.add_argument('--data-root',default='/root/openclaw-data');p.add_argument('--backup-root',default='/root/utide-mail-backups');a=p.parse_args()
    root=Path(a.data_root).resolve();channel=Path(a.plugin_dir).resolve();plugin=root/'extensions/utide-crm-tools'
    if not channel.is_relative_to(root):raise ValueError('Channel is outside the named data root')
    files=[root/'openclaw.json']+[channel/'dist/src'/name for name in ('utide-entry.mjs','save-grant.mjs','save-intent.mjs')]
    for workspace in ('wecom-crm','wecom-crm-production'):
        base=root/'workspace'/workspace;files.append(base/'AGENTS.md')
        files.extend(base/'skills'/skill/'SKILL.md' for skill in ('utide-first-contact-email','utide-inquiry-reply'))
    if any(path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root) for path in files):raise ValueError('Client source missing or unsafe')
    package=json.loads((plugin/'package.json').read_text());members={'package.json','openclaw.plugin.json'}
    if package.get('name')!='openclaw-plugin-utide-crm-tools':raise ValueError('Unexpected business plugin')
    for item in package.get('files',[]):
        path=plugin/item
        if path.is_symlink() or not path.resolve().is_relative_to(plugin):raise ValueError('Unsafe package member')
        members.update(str(member.relative_to(plugin)) for member in path.rglob('*') if member.is_file()) if path.is_dir() else members.add(item)
    for name in members:
        path=plugin/name
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(plugin) or any(part.startswith('.env') or part=='.private' for part in Path(name).parts):raise ValueError('Unsafe public plugin member')
    backup=Path(a.backup_root)/('smtp-client-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir(parents=True,mode=0o700)
    with tarfile.open(backup/'client-files.tar.gz','w:gz') as tar:
        for path in files:tar.add(path,arcname=str(path.relative_to(root)),recursive=False)
    with tarfile.open(backup/'crm-tools-before.tgz','w:gz') as tar:
        for name in sorted(members):tar.add(plugin/name,arcname='package/'+name,recursive=False)
    rollback='''#!/bin/sh
set -eu
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
(cd "$HERE" && sha256sum -c SHA256SUMS)
tar -xzf "$HERE/client-files.tar.gz" -C ROOT_PATH
docker cp "$HERE/crm-tools-before.tgz" openclaw_20260312:/tmp/utide-crm-tools-rollback.tgz
docker exec openclaw_20260312 openclaw plugins install /tmp/utide-crm-tools-rollback.tgz --force --accept-capabilities
docker exec openclaw_20260312 openclaw config validate --json
docker restart openclaw_20260312
'''.replace('ROOT_PATH',shlex.quote(str(root)))
    (backup/'rollback.sh').write_text(rollback)
    for path in backup.iterdir():os.chmod(path,0o600)
    (backup/'SHA256SUMS').write_text(''.join(hashlib.sha256(path.read_bytes()).hexdigest()+'  '+path.name+'\n' for path in sorted(backup.iterdir())))
    print('Client backup completed. Installed plugin version: '+str(package.get('version'))+'. Private backup: '+str(backup))
    print('Rollback after disabling sending and reviewing later manual changes: sh '+str(backup/'rollback.sh'))

if __name__=='__main__':main()
