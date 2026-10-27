"""Build a guarded overlay for compact persistent rules and their installer."""
import hashlib
import json
from pathlib import Path
import tarfile
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-wecom-v5-compact-rules-20261024-r1'
FILES=('modules/wecom_entry/tools/install_rules.py','modules/wecom_entry/runtime/AGENTS.fragment.md')
INSTALL='''import argparse,hashlib,json,shutil
from pathlib import Path
from datetime import datetime,timezone
p=argparse.ArgumentParser();p.add_argument('--release-dir',required=True);p.add_argument('--apply',action='store_true');p.add_argument('--backup-root');a=p.parse_args()
base=Path(__file__).resolve().parent;root=Path(a.release_dir).resolve();manifest=json.loads((base/'manifest.json').read_text());plan={}
digest=lambda b:hashlib.sha256(b).hexdigest()
for name,m in manifest.items():
 target=root/name;data=(base/name).read_bytes()
 if target.is_symlink() or not target.resolve().is_relative_to(root):raise SystemExit('Unsafe target')
 if digest(data)!=m['after']:raise SystemExit('Package mismatch: '+name)
 current=target.read_bytes()
 if digest(current)==m['after']:continue
 if digest(current) not in m['accepted']:raise SystemExit('Unknown release file, stopped: '+name)
 if name.endswith('.py'):compile(data,name,'exec')
 plan[name]=data
if not plan:print('Compact rules overlay already installed');raise SystemExit(0)
if not a.apply:print('Compact rules overlay validated; preview only');raise SystemExit(0)
if not a.backup_root:raise SystemExit('--backup-root required')
backup=Path(a.backup_root)/('compact-rules-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'));backup.mkdir(parents=True,mode=0o700)
for name in plan:
 dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,dest)
for name,data in plan.items():(root/name).write_bytes(data)
print('Release rules/installer updated only; workspace unchanged, no restart. Backup: '+str(backup))
'''

def main():
    payload={name:(ROOT/name).read_bytes() for name in FILES}
    manifest={}
    with tarfile.open(ROOT/'dist/utide-mail-release-20261024-v5-r1.tar.gz') as t:
        for name,data in payload.items():
            old=t.extractfile('utide-mail-release-20261024-v5-r1/'+name).read()
            manifest[name]={'accepted':[hashlib.sha256(old).hexdigest()],'after':hashlib.sha256(data).hexdigest()}
    with tarfile.open(ROOT/'dist/utide-wecom-v5-rules-20261024-r1.tar.gz') as t:
        old=t.extractfile('utide-wecom-v5-rules-20261024-r1/install_rules.py').read()
        manifest[FILES[0]]['accepted'].append(hashlib.sha256(old).hexdigest())
    payload['manifest.json']=json.dumps(manifest,indent=2).encode()
    payload['install.py']=INSTALL.encode()
    payload['README.md']=b'# Compact persistent rules\nApply to the extracted full v5-r1 release, then preview workspace rules and skills.\nNo backend, plugin, live workspace or Gateway changes are made by this overlay.\nDetailed mail procedures remain in existing mail/research Skills. Team rules outside the scope markers are preserved.\n'
    payload['SHA256SUMS']=''.join(hashlib.sha256(v).hexdigest()+'  '+k+'\n' for k,v in sorted(payload.items())).encode()
    output=ROOT/'dist'/(NAME+'.tar.gz')
    with output.open('xb') as f:f.write(archive_bytes({NAME+'/'+k:v for k,v in payload.items()}))
    output.with_suffix(output.suffix+'.sha256').write_text(hashlib.sha256(output.read_bytes()).hexdigest()+'  '+output.name+'\n',encoding='utf-8')
    print(output)

if __name__=='__main__':main()
