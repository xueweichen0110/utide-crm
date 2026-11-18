"""Upgrade exactly three reviewed channel helpers; preserve monitor/UI and config."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

ROOT=Path(__file__).resolve().parents[1]
def build_plan(plugin,checker=None):
    plugin=Path(plugin).resolve();meta=json.loads((plugin/'package.json').read_text())
    if (meta.get('name'),meta.get('version'))!=('@wecom/wecom-openclaw-plugin','2026.7.2'):raise ValueError('Unsupported channel version')
    monitor=(plugin/'dist/src/monitor.js').read_text()
    if any(word not in monitor for word in ('noteUserMessage','attachmentIntake','uiText')):raise ValueError('Entry hooks missing')
    manifest=json.loads((ROOT/'channel-manifest.json').read_text())
    expected={'dist/src/utide-entry.mjs','dist/src/save-grant.mjs','dist/src/save-intent.mjs'}
    if set(manifest)!=expected:raise ValueError('Unexpected patch scope')
    plan={}
    digest=lambda data:hashlib.sha256(data.replace(b'\r\r\n',b'\n').replace(b'\r\n',b'\n')).hexdigest()
    for name,entry in manifest.items():
        path=plugin/name
        if path.is_symlink() or not path.resolve().is_relative_to(plugin):raise ValueError('Unsafe target')
        old=path.read_bytes();data=(ROOT/'channel-payload'/name).read_bytes()
        if digest(data)!=entry['after']:raise ValueError('Package mismatch')
        if digest(old)==entry['after']:continue
        if digest(old) not in entry['accepted']:raise ValueError('Unknown helper; unchanged: '+name)
        if checker:checker(data)
        plan[name]=(old,data)
    return plan

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--plugin-dir',required=True)
    p.add_argument('--container',default='openclaw_20260312');p.add_argument('--apply',action='store_true')
    p.add_argument('--backup-root',default='/root/utide-mail-backups');a=p.parse_args()
    def check(data):subprocess.run(['docker','exec','-i',a.container,'node','--input-type=module','--check'],input=data,capture_output=True,check=True,timeout=20)
    plugin=Path(a.plugin_dir).resolve();plan=build_plan(plugin,check)
    if not a.apply:print('Three channel helper baselines and syntax checked; preview only.');return
    if not plan:print('Channel helpers already updated.');return
    if any((plugin/name).read_bytes()!=old for name,(old,_) in plan.items()):raise ValueError('Source changed')
    backup=Path(a.backup_root)/('smtp-channel-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir(parents=True,mode=0o700)
    for name,(old,_) in plan.items():
        path=backup/name;path.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(plugin/name,path)
    try:
        for name,(_,data) in plan.items():
            target=plugin/name;temp=target.with_name(target.name+'.smtp.tmp')
            with temp.open('xb') as stream:stream.write(data)
            temp.replace(target)
    except Exception:
        for name,(old,_) in plan.items():(plugin/name).write_bytes(old)
        raise
    print('Channel helpers updated; gateway not restarted. Backup: '+str(backup))

if __name__=='__main__':main()
