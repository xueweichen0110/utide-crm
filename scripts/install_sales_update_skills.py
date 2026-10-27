"""Preflight all selected workspaces, then back up and update reviewed Skills only."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
from scripts.patch_wecom_ui import apply_plan

ROOT=Path(__file__).resolve().parents[1]

def build_plan(workspace):
    workspace=Path(workspace).resolve();plan={}
    for name,entry in json.loads((ROOT/'skills-manifest.json').read_text()).items():
        target=workspace/name
        if target.is_symlink() or not target.resolve().is_relative_to(workspace):raise ValueError('Unsafe Skill path: '+name)
        data=(ROOT/'openclaw-handoff/workspace/wecom-crm'/name).read_bytes()
        digest=lambda value:hashlib.sha256(value.replace(b'\r\r\n',b'\n').replace(b'\r\n',b'\n')).hexdigest()
        if digest(data)!=entry['after']:raise ValueError('Skill package mismatch: '+name)
        if target.exists():
            current=digest(target.read_bytes())
            if current==entry['after']:continue
            if current not in entry['accepted']:raise ValueError('Unknown Skill baseline; unchanged: '+name)
        elif not entry.get('allow_create'):raise ValueError('Skill missing: '+name)
        plan[name]=data
    return plan

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace',action='append',required=True);parser.add_argument('--apply',action='store_true')
    parser.add_argument('--backup-root',default='/root/utide-mail-backups');args=parser.parse_args()
    plans={Path(w).resolve():build_plan(w) for w in args.workspace}
    if not args.apply:print('All selected Skill baselines checked; preview only');return
    for workspace,plan in plans.items():
        if build_plan(workspace)!=plan:raise ValueError('Skill changed during preflight')
    for workspace,plan in plans.items():
        if not plan:continue
        backup=Path(args.backup_root)/('sales-skills-'+workspace.name+'-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
        for name in plan:(workspace/name).parent.mkdir(parents=True,exist_ok=True)
        apply_plan(workspace,plan,backup,lambda data:None)
        print('Skills updated; backup: '+str(backup))

if __name__=='__main__':main()
