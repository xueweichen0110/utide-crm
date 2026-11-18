"""Preview first: known helper hashes, existing conversation patch and file intake."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
from scripts.install_mail_conversation import patch_monitor
from scripts.patch_wecom_ui import apply_plan
from scripts.patch_attachment_order import patch_monitor as patch_attachment_order

ROOT=Path(__file__).resolve().parents[1]
def digest(data):return hashlib.sha256(data.replace(b'\r\r\n',b'\n').replace(b'\r\n',b'\n')).hexdigest()
def build_plan(plugin):
    plugin=Path(plugin).resolve()
    meta=json.loads((plugin/'package.json').read_text())
    if (meta.get('name'),meta.get('version'))!=('@wecom/wecom-openclaw-plugin','2026.7.2'):raise ValueError('Unsupported channel')
    manifest=json.loads((ROOT/'unified-channel-manifest.json').read_text())
    plan={}
    for name,entry in manifest.items():
        target=plugin/name;data=(ROOT/entry['source']).read_bytes()
        if target.is_symlink() or not target.resolve().is_relative_to(plugin):raise ValueError('Unsafe target')
        if digest(data)!=entry['after']:raise ValueError('Package mismatch')
        if target.exists():
            old=target.read_bytes()
            if digest(old)==entry['after']:continue
            if digest(old) not in entry['accepted']:raise ValueError('Unknown helper: '+name)
        elif not entry.get('allow_create'):raise ValueError('Missing prerequisite: '+name)
        plan[name]=data
    target=plugin/'dist/src/monitor.js'
    if target.is_symlink() or not target.resolve().is_relative_to(plugin):raise ValueError('Unsafe monitor')
    old=target.read_text(encoding='utf-8')
    monitor_rules=ROOT/'monitor-baselines.json'
    if monitor_rules.exists() and digest(old.encode()) not in json.loads(monitor_rules.read_text())['accepted']:
        raise ValueError('Unknown monitor fingerprint; read-only source review required, no force overwrite')
    updated=patch_monitor(old).replace('batchId:mailBatch?.batch_id || null','batchId:mailBatch?.batch_id || mailBatch?.file_id || null')
    if monitor_rules.exists():updated=patch_attachment_order(updated)
    if updated!=old:plan['dist/src/monitor.js']=updated.encode()
    return plan

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--plugin-dir',required=True)
    p.add_argument('--node-container');p.add_argument('--apply',action='store_true')
    p.add_argument('--backup-root',default='/root/utide-mail-backups');a=p.parse_args()
    plugin=Path(a.plugin_dir).resolve();plan=build_plan(plugin)
    def check(data):
        cmd=['docker','exec','-i',a.node_container,'node'] if a.node_container else ['node']
        subprocess.run(cmd+['--input-type=module','--check'],input=data,capture_output=True,check=True,timeout=20)
    for data in plan.values():check(data)
    if not a.apply:print('Verified unified channel; preview only. Files: '+', '.join(plan));return
    if build_plan(plugin)!=plan:raise ValueError('Source changed')
    backup=Path(a.backup_root)/('unified-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    if plan:apply_plan(plugin,plan,backup,check)
    print('Installed; gateway not restarted. Backup: '+str(backup))
if __name__=='__main__':main()
