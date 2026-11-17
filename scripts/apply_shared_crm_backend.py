"""Preview-first backend source installation; exact known baselines only."""
import argparse,hashlib,json,shutil
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def digest(data):return hashlib.sha256(data.replace(b'\r\n',b'\n')).hexdigest()
def plan(target_root):
    target_root=Path(target_root).resolve()
    manifest=json.loads((ROOT/'backend-release-manifest.json').read_text())
    changes={}
    for name,item in manifest.items():
        relative=Path(name)
        if relative.is_absolute() or '..' in relative.parts:raise ValueError('Unsafe manifest path')
        target=target_root/relative;source=ROOT/'backend'/relative
        if target.is_symlink() or not target.resolve().is_relative_to(target_root):raise ValueError('Unsafe target: '+name)
        content=source.read_bytes()
        if digest(content)!=item['after']:raise ValueError('Payload checksum mismatch: '+name)
        if target.exists():
            before=digest(target.read_bytes())
            if before==item['after']:continue
            if before not in item['accepted']:raise ValueError('Unknown target baseline, unchanged: '+name)
        elif not item['allow_create']:raise ValueError('Missing existing prerequisite: '+name)
        if name.endswith('.py'):compile(content,name,'exec')
        changes[name]=content
    return changes

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True);p.add_argument('--apply',action='store_true');p.add_argument('--backup-root');a=p.parse_args()
    changes=plan(a.root)
    if not a.apply:print(json.dumps({'mode':'preview','files':list(changes)}));return
    if not a.backup_root:p.error('apply requires --backup-root')
    root=Path(a.root).resolve();backup=Path(a.backup_root).resolve()/('crm-backend-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    if backup.is_relative_to(root):raise ValueError('Use a backup directory outside source tree')
    if plan(root)!=changes:raise ValueError('Files changed since preflight')
    for name,data in changes.items():
        target=root/name
        if target.exists():
            saved=backup/name;saved.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,saved)
        target.parent.mkdir(parents=True,exist_ok=True)
        temp=target.with_name(target.name+'.crm-release.tmp');temp.write_bytes(data);temp.replace(target)
    print('Sources updated; no migration, build, restart or deployment performed. Backup: '+str(backup))
if __name__=='__main__':main()
