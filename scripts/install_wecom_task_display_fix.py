"""Check exact helper baselines, back up, then apply only two helper files."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plugin-dir',required=True)
    parser.add_argument('--container',default='openclaw_20260312')
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--backup-root',default='/root/utide-mail-backups')
    args=parser.parse_args();base=Path(__file__).resolve().parent
    plugin=Path(args.plugin_dir).resolve()
    meta=json.loads((plugin/'package.json').read_text())
    if meta.get('name')!='@wecom/wecom-openclaw-plugin' or meta.get('version')!='2026.7.2':
        raise SystemExit('Unsupported channel version; stopped')
    grant=(plugin/'dist/src/save-grant.mjs').read_text()
    monitor=(plugin/'dist/src/monitor.js').read_text()
    if 'export function hasPendingMerge' not in grant or any(anchor not in monitor for anchor in ['attachmentIntake','noteUserMessage','uiText']):
        raise SystemExit('Required existing entry/UI hooks missing; stopped')
    manifest=json.loads((base/'manifest.json').read_text());plan={}
    if set(manifest)!={'dist/src/utide-entry.mjs','dist/src/utide-wecom-ui.mjs'}:
        raise SystemExit('Unexpected patch scope')
    for name,entry in manifest.items():
        target=plugin/name
        if target.is_symlink() or not target.resolve().is_relative_to(plugin):raise SystemExit('Unsafe helper path')
        old=target.read_bytes();data=(base/'payload'/name).read_bytes()
        if hashlib.sha256(data).hexdigest()!=entry['after']:raise SystemExit('Package checksum mismatch')
        if old==data:continue
        fingerprints={hashlib.sha256(old).hexdigest(),hashlib.sha256(old.replace(b'\r\n',b'\n')).hexdigest()}
        if not fingerprints.intersection(entry['accepted_before']):raise SystemExit('Unknown installed helper; stopped: '+name)
        subprocess.run(['docker','exec','-i',args.container,'node','--input-type=module','--check'],input=data,check=True,capture_output=True,timeout=20)
        plan[name]=(old,data)
    if not plan:print('Same patch already installed');return
    if not args.apply:print('Two helper baselines and syntax checked; preview only');return
    backup=Path(args.backup_root)/('wecom-task-display-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir(parents=True,mode=0o700)
    for name,(old,data) in plan.items():
        if (plugin/name).read_bytes()!=old:raise SystemExit('Source changed; stopped')
        saved=backup/name;saved.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(plugin/name,saved)
    try:
        for name,(_,data) in plan.items():
            target=plugin/name;temp=target.with_name(target.name+'.task-display.tmp')
            with temp.open('xb') as stream:stream.write(data)
            temp.replace(target)
    except Exception:
        for name,(old,_) in plan.items():(plugin/name).write_bytes(old)
        raise
    print('Two shared channel helpers updated; services not restarted. Backup: '+str(backup))

if __name__=='__main__':main()
