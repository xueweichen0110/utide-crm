"""Preview by default; apply requires an explicit flag and creates a backup."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import shutil
from datetime import datetime

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--plugin-dir',required=True)
    p.add_argument('--container',default='openclaw_20260312')
    p.add_argument('--apply',action='store_true')
    a=p.parse_args()
    root=Path(__file__).resolve().parent
    plugin=Path(a.plugin_dir).resolve()
    manifest=json.loads((root/'manifest.json').read_text())
    changed=[]
    for name,hashes in manifest.items():
        current=hashlib.sha256((plugin/name).read_bytes()).hexdigest()
        data=(root/'payload'/name).read_bytes()
        if hashlib.sha256(data).hexdigest()!=hashes['after']: raise SystemExit('Package checksum mismatch')
        if current==hashes['after']: continue
        if current not in hashes.get('accepted_before',[hashes['before']]): raise SystemExit('Installed source changed; stopped: '+name)
        subprocess.run(['docker','exec','-i',a.container,'node','--input-type=module','--check'],input=data,check=True)
        changed.append(name)
    if not changed: print('Same patch already installed'); return
    print('Validated: '+', '.join(changed))
    if not a.apply: print('Preview only; use --apply'); return
    backup=Path('/root/utide-mail-backups')/('wecom-progress-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir(parents=True,mode=0o700)
    for name in changed:
        dst=backup/name; dst.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(plugin/name,dst)
    try:
        for name in changed:
            target=plugin/name
            temp=target.with_name(target.name+'.utide-progress.tmp')
            temp.write_bytes((root/'payload'/name).read_bytes())
            temp.replace(target)
    except Exception:
        for name in changed: shutil.copy2(backup/name,plugin/name)
        raise
    print('Applied, not restarted. Backup: '+str(backup))
if __name__=='__main__': main()
