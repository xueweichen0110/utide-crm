"""Install this release's channel increment only on a fingerprinted known monitor."""
import argparse,hashlib,json,subprocess
from datetime import datetime,timezone
from pathlib import Path
from scripts.patch_attachment_order import patch_monitor
from scripts.patch_wecom_ui import apply_plan
ROOT=Path(__file__).resolve().parents[1]

def digest(data):return hashlib.sha256(data.replace(b'\r\n',b'\n')).hexdigest()
def build_plan(plugin):
    plugin=Path(plugin).resolve()
    meta=json.loads((plugin/'package.json').read_text(encoding='utf-8'))
    if (meta.get('name'),meta.get('version'))!=('@wecom/wecom-openclaw-plugin','2026.7.2'):raise ValueError('Unsupported channel package')
    manifest=json.loads((ROOT/'channel-release-manifest.json').read_text(encoding='utf-8'))
    plan={}
    monitor=plugin/'dist/src/monitor.js'
    if monitor.is_symlink() or not monitor.resolve().is_relative_to(plugin):raise ValueError('Unsafe monitor target')
    source=monitor.read_bytes()
    if digest(source) not in manifest['monitor_accepted']:raise ValueError('Unknown monitor fingerprint; provide read-only source review before release, no force overwrite')
    updated=patch_monitor(source.decode('utf-8')).encode()
    if updated!=source:plan['dist/src/monitor.js']=updated
    for name,item in manifest['helpers'].items():
        target=plugin/name;payload=(ROOT/item['source']).read_bytes()
        if digest(payload)!=item['after']:raise ValueError('Payload changed')
        if target.is_symlink() or not target.resolve().is_relative_to(plugin):raise ValueError('Unsafe helper target')
        if target.exists():
            if digest(target.read_bytes())==item['after']:continue
            if digest(target.read_bytes()) not in item['accepted']:raise ValueError('Unknown helper fingerprint: '+name)
        elif not item.get('allow_create'):raise ValueError('Missing prerequisite helper: '+name)
        plan[name]=payload
    return plan

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--plugin-dir',required=True);p.add_argument('--apply',action='store_true');p.add_argument('--backup-root');a=p.parse_args()
    plan=build_plan(a.plugin_dir)
    def check(data):subprocess.run(['node','--input-type=module','--check'],input=data,capture_output=True,check=True,timeout=20)
    for data in plan.values():check(data)
    if not a.apply:print(json.dumps({'mode':'preview','files':list(plan)}));return
    if not a.backup_root:p.error('apply requires --backup-root')
    if build_plan(a.plugin_dir)!=plan:raise ValueError('Sources changed since preflight')
    backup=Path(a.backup_root)/('crm-channel-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    apply_plan(Path(a.plugin_dir).resolve(),plan,backup,check)
    print('Applied known files; gateway not reloaded. Backup: '+str(backup))
if __name__=='__main__':main()
