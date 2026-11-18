"""Install reviewed mail Skills and only the managed AGENTS fragment, with backups."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
from scripts.install_sales_update_skills import build_plan as skill_plan
from scripts.patch_wecom_ui import apply_plan

ROOT=Path(__file__).resolve().parents[1]
def digest(data):return hashlib.sha256(data.replace(b'\r\r\n',b'\n').replace(b'\r\n',b'\n').strip()).hexdigest()
def build_plan(workspace):
    workspace=Path(workspace).resolve();plan=skill_plan(workspace)
    target=workspace/'AGENTS.md'
    if target.is_symlink() or not target.resolve().is_relative_to(workspace):raise ValueError('Unsafe AGENTS')
    old=target.read_bytes();text=old.decode('utf-8')
    start='<!-- UTIDE_SALES_SCOPE_V2 -->';end='<!-- /UTIDE_SALES_SCOPE_V2 -->'
    if text.count(start)!=1 or text.count(end)!=1:raise ValueError('Unknown AGENTS markers')
    left=text.index(start);right=text.index(end)+len(end)
    manifest=json.loads((ROOT/'rules-manifest.json').read_text())
    data=(ROOT/'AGENTS.fragment.md').read_bytes()
    if digest(data)!=manifest['after']:raise ValueError('Rules payload mismatch')
    current=digest(text[left:right].encode())
    if current!=manifest['after']:
        if current not in manifest['accepted']:raise ValueError('Customized AGENTS fragment; unchanged')
        plan['AGENTS.md']=(text[:left]+data.decode('utf-8').strip()+text[right:]).encode()
    return plan

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--workspace',action='append',required=True)
    p.add_argument('--apply',action='store_true');p.add_argument('--backup-root',default='/root/utide-mail-backups');a=p.parse_args()
    plans={Path(folder).resolve():build_plan(folder) for folder in a.workspace}
    if not a.apply:print('All workspace Skills and managed AGENTS fragments checked; preview only.');return
    originals={folder:{name:(folder/name).read_bytes() for name in plan} for folder,plan in plans.items()}
    if any(build_plan(folder)!=plan for folder,plan in plans.items()):raise ValueError('Workspace changed')
    backup=Path(a.backup_root)/('smtp-workspaces-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    try:
        for folder,plan in plans.items():
            if plan:apply_plan(folder,plan,backup/folder.name,lambda data:None)
    except Exception:
        for folder,files in originals.items():
            for name,data in files.items():(folder/name).write_bytes(data)
        raise
    print('Workspace Skills/rules updated; gateway not restarted. Backup: '+str(backup))

if __name__=='__main__':main()
