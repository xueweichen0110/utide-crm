"""Back up and install only verified HTML-recovery mail Skill changes."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
from scripts.patch_wecom_ui import apply_plan

ROOT=Path(__file__).resolve().parents[1]


def build_plan(workspace):
    workspace=Path(workspace).resolve();plan={}
    manifest=json.loads((ROOT/'skill-manifest.json').read_text())
    for name,entry in manifest.items():
        target=workspace/name
        if target.is_symlink() or not target.resolve().is_relative_to(workspace) or not target.is_file():
            raise ValueError('Missing or unsafe deployed Skill: '+name)
        before=target.read_bytes()
        current=hashlib.sha256(before.replace(b'\r\n',b'\n')).hexdigest()
        if current not in (entry['before'],entry['after']):raise ValueError('Unknown Skill baseline: '+name)
        data=(ROOT/'openclaw-handoff/workspace/wecom-crm'/name).read_bytes()
        if hashlib.sha256(data.replace(b'\r\n',b'\n')).hexdigest()!=entry['after']:
            raise ValueError('Skill package mismatch')
        if current!=entry['after']:plan[name]=data
    return plan


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace',required=True,action='append')
    parser.add_argument('--apply',action='store_true');parser.add_argument('--backup-root')
    args=parser.parse_args()
    plans={Path(w).resolve():build_plan(w) for w in args.workspace}
    if not args.apply:print('Both mail Skill baselines checked; no changes');return
    if not args.backup_root:parser.error('--backup-root required')
    for workspace,plan in plans.items():
        if not plan:print('HTML mail Skill already installed: '+str(workspace));continue
        if build_plan(workspace)!=plan:raise ValueError('Workspace changed during preflight')
        backup=Path(args.backup_root)/('html-mail-skill-'+workspace.name+'-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
        apply_plan(workspace,plan,backup,lambda data:None)
        print('HTML mail Skill installed; backup: '+str(backup))


if __name__=='__main__':main()
