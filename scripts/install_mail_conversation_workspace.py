"""Update only verified managed rules and the sales workflow reference; preview by default."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
from scripts.patch_wecom_ui import apply_plan

ROOT=Path(__file__).resolve().parents[1]
def digest(data):return hashlib.sha256(data.replace(b'\r\n',b'\n').strip()).hexdigest()

def build_plan(workspace):
    workspace=Path(workspace).resolve();plan={}
    manifest=json.loads((ROOT/'workspace-manifest.json').read_text(encoding='utf-8'))
    for name,entry in manifest.items():
        target=workspace/name
        if target.is_symlink() or not target.resolve().is_relative_to(workspace):raise ValueError('Unsafe target')
        data=(ROOT/entry['source']).read_bytes()
        if not target.exists():
            if entry.get('allow_create'):
                if digest(data)!=entry['after']:raise ValueError('Package mismatch')
                plan[name]=data;continue
            raise ValueError('Missing workspace prerequisite: '+name)
        old=target.read_bytes()
        if digest(data)!=entry['after']:raise ValueError('Package mismatch')
        if name=='AGENTS.md':
            start=b'<!-- UTIDE_SALES_SCOPE_V2 -->';end=b'<!-- /UTIDE_SALES_SCOPE_V2 -->'
            if old.count(start)!=1 or old.count(end)!=1:raise ValueError('Unknown managed rules')
            left=old.index(start);right=old.index(end)+len(end);section=old[left:right]
        else:left,right,section=0,len(old),old
        if digest(section)==entry['after']:continue
        if digest(section) not in entry['accepted']:raise ValueError('Customized workspace file; unchanged: '+name)
        plan[name]=old[:left]+data.strip()+old[right:]
    return plan

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--workspace',action='append',required=True)
    p.add_argument('--apply',action='store_true');p.add_argument('--backup-root',default='/root/utide-mail-backups');a=p.parse_args()
    plans={Path(w).resolve():build_plan(w) for w in a.workspace}
    if not a.apply:print('Workspace rules/reference verified; preview only.');return
    backup=Path(a.backup_root)/('conversation-workspace-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    for workspace,plan in plans.items():
        if build_plan(workspace)!=plan:raise ValueError('Workspace changed')
        if plan:apply_plan(workspace,plan,backup/workspace.name,lambda data:None)
    print('Rules/reference updated; gateway not restarted. Backup: '+str(backup))
if __name__=='__main__':main()
