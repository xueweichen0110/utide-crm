"""Apply reviewed r9 monitor fingerprints to release metadata only; no live channel writes."""
import argparse,hashlib,json,shutil,uuid
from datetime import datetime,timezone
from pathlib import Path
BASE=Path(__file__).resolve().parent

def sha(data):return hashlib.sha256(data).hexdigest()
def plan(root):
    root=Path(root).resolve()
    spec=json.loads((BASE/'PATCH.json').read_text())
    if json.loads((root/'RELEASE.json').read_text()).get('release')!=spec['release']:raise ValueError('Not the expected r9 release')
    changes={}
    for name,entry in spec['files'].items():
        target=root/name
        if target.is_symlink() or not target.resolve().is_relative_to(root):raise ValueError('Unsafe release metadata target')
        current=sha(target.read_bytes())
        if current not in entry['accepted']:raise ValueError('Unknown release metadata: '+name)
        data=(BASE/entry['source']).read_bytes()
        if sha(data)!=entry['after']:raise ValueError('Patch payload mismatch')
        if current!=entry['after']:changes[name]=data
    # Other release files must still match the original package; metadata-only
    # allowlisting must not conceal unrelated local edits.
    for line in (BASE/'original-release-SHA256SUMS').read_text().splitlines():
        digest,name=line.split('  ',1)
        if name in spec['files']:continue
        target=root/name
        if target.is_symlink() or not target.resolve().is_relative_to(root):raise ValueError('Unsafe release file')
        if sha(target.read_bytes())!=digest:raise ValueError('Other release file changed: '+name)
    return changes

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--release-dir',required=True);p.add_argument('--apply',action='store_true');p.add_argument('--backup-root');a=p.parse_args()
    root=Path(a.release_dir).resolve();changes=plan(root)
    if not a.apply:print(json.dumps({'mode':'preview','metadata_files':list(changes),'live_channel_modified':False}));return
    if not changes:print('Already applied; no changes.');return
    if not a.backup_root:p.error('--apply requires --backup-root')
    backup=Path(a.backup_root).resolve()/('r9-monitor-baseline-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    if backup.is_relative_to(root):raise ValueError('Backup must be outside release directory')
    if plan(root)!=changes:raise ValueError('Release changed during preflight')
    for name in changes:
        saved=backup/name;saved.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,saved)
    for name,data in changes.items():
        target=root/name;temp=target.with_name(target.name+'.'+uuid.uuid4().hex+'.tmp')
        with temp.open('xb') as stream:stream.write(data)
        temp.replace(target)
    print('Reviewed r9 metadata updated. No channel/API/workspace file or service changed. Backup: '+str(backup))
if __name__=='__main__':main()
