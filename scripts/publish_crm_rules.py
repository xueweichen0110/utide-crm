"""Preview-first company CRM Skill release; preserve existing workspace rules."""
import argparse,hashlib,json
from datetime import datetime,timezone
from pathlib import Path
import shutil
ROOT=Path(__file__).resolve().parents[1]
SKILL='skills/utide-lead-customer-management/SKILL.md'
START='<!-- UTIDE_CRM_RULES_RELEASE_START -->'
END='<!-- UTIDE_CRM_RULES_RELEASE_END -->'

def plan(workspace):
    workspace=Path(workspace).resolve()
    skill=(ROOT/'openclaw-handoff/workspace/wecom-crm'/SKILL).read_bytes()
    version='crm-'+hashlib.sha256(skill).hexdigest()[:16]
    agents=workspace/'AGENTS.md'
    if agents.is_symlink():raise ValueError('Symlink workspace rules rejected')
    existing=agents.read_text(encoding='utf-8') if agents.exists() else ''
    if existing.count(START)!=existing.count(END) or existing.count(START)>1:raise ValueError('Invalid managed block')
    if START in existing:
        a=existing.index(START);b=existing.index(END)+len(END);existing=existing[:a]+existing[b:]
    block=f'{START}\n公司CRM规则版本：{version}。客户、联系人、活动、商机按本轮明确要求分别或组合预览，人工确认后写PG；客户新建默认新线索，不强制使用旧线索表。仅公司通用规则可共享，私人记忆和资料不得写入此Skill。\n{END}'
    files={SKILL:skill,'AGENTS.md':(existing.rstrip()+'\n\n'+block+'\n').encode()}
    manifest={'version':version,'files':{name:hashlib.sha256(data).hexdigest() for name,data in files.items()}}
    files['CRM_RULES_RELEASE.json']=(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode()
    for name in files:
        target=workspace/name
        if not target.resolve().is_relative_to(workspace) or target.is_symlink():raise ValueError('Unsafe release target')
    return manifest,files

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--workspace',required=True);p.add_argument('--apply',action='store_true');p.add_argument('--backup-root')
    a=p.parse_args();workspace=Path(a.workspace).resolve();manifest,files=plan(workspace)
    print(json.dumps(manifest,ensure_ascii=False,indent=2))
    if not a.apply:print('Preview only; no files changed.');return
    if not a.backup_root:p.error('--apply requires --backup-root outside shared workspace')
    backup=Path(a.backup_root).resolve()/('crm-rules-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    if backup.is_relative_to(workspace):raise ValueError('Backups must stay outside shared workspace')
    for name,data in files.items():
        target=workspace/name
        if target.exists():
            saved=backup/name;saved.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,saved)
        target.parent.mkdir(parents=True,exist_ok=True)
        tmp=target.with_name(target.name+'.crm-release.tmp');tmp.write_bytes(data);tmp.replace(target)
    print('Published company files; existing-session adoption still requires verification. Backup: '+str(backup))
if __name__=='__main__':main()
