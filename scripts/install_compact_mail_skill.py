"""Upgrade only the verified v3 first-contact Skill and its progressive reference."""
import argparse
from datetime import datetime, timezone
import hashlib
from pathlib import Path

from scripts.patch_wecom_ui import apply_plan

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'openclaw-handoff/workspace/wecom-crm'
ENTRY='skills/utide-first-contact-email/SKILL.md'
REFERENCE='skills/utide-first-contact-email/references/sales-workflow.md'
V3='cd4681958971df965e98af11a5f0efbba5632854eafa513117cba1a731520289'


def build_plan(workspace):
    workspace=Path(workspace).resolve();plan={}
    for name in (ENTRY,REFERENCE):
        target=workspace/name;after=(SOURCE/name).read_bytes()
        if target.is_symlink() or not target.resolve().is_relative_to(workspace):
            raise ValueError('Unsafe Skill path: '+name)
        if target.exists():
            before=target.read_bytes()
            if before==after:continue
            if name!=ENTRY or hashlib.sha256(before.replace(b'\r\n',b'\n')).hexdigest()!=V3:
                raise ValueError('Unknown Skill baseline: '+name)
        elif name==ENTRY:raise ValueError('Deployed mail Skill missing')
        plan[name]=after
    return plan


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace',action='append',required=True)
    parser.add_argument('--apply',action='store_true');parser.add_argument('--backup-root')
    args=parser.parse_args()
    # Validate every selected workspace before modifying either environment.
    plans={Path(w).resolve():build_plan(w) for w in args.workspace}
    if not args.apply:
        print('Compact mail Skill preflight passed; no changes');return
    if not args.backup_root:parser.error('--backup-root required')
    for workspace,plan in plans.items():
        if not plan:print('Compact Skill already installed: '+str(workspace));continue
        if build_plan(workspace)!=plan:raise ValueError('Skill changed after preflight')
        backup=Path(args.backup_root)/('compact-mail-skill-'+workspace.name+'-'+
            datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
        for name in plan:(workspace/name).parent.mkdir(parents=True,exist_ok=True)
        apply_plan(workspace,plan,backup,lambda data:None)
        print('Compact Skill installed; backup: '+str(backup))


if __name__=='__main__':main()
