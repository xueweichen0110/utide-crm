"""Update only verified deployed mail Skill text; preserve product references and other workspace files."""
import argparse
from datetime import datetime,timezone
import hashlib
from pathlib import Path
from scripts.patch_wecom_ui import apply_plan

ROOT=Path(__file__).resolve().parents[3]
PREVIOUS={
    'utide-first-contact-email':{'25ffb25f9d91588ed77b03b104d1ceea0b9a7c76a1088f54552884bea4d9b41d','72c18e7c4e115f13a070ea0afb73e298864abbc805a472871b4f4d6d20c61f44','87a609fd3baa54d04026d0e93b9c718c9a2df55e9a5a1d132356b71d726859ca','e1fe0fe39312a7bd3448f6d1f883c6b086bc2b5628cafbc36986f27841a71650','6e2f141afda8681256cb533692ff586f4a11bc8344bc228e25193d9bf63b9789'},
    'utide-inquiry-reply':{'c7bedcf8e234cecbcb56eef84994de27aa90c1b01da09d7fbc8c56f5c4775a4e','dcfcbe155d8136e2cc8d0cee2b02e06ac4d2900fbf22536ff3659b395570211f','f5e86394a5d1e90c7db984b247c07d1d3cbb9b44b7dcd984958c5a6a0970204e'},
}
PREVIOUS['utide-first-contact-email'].add('1c81df4fa5bdd61214b71fbf5ed00df16421461e9cf618ee968507b78a3829ca')
PREVIOUS['utide-inquiry-reply'].add('13045a221dd4b0c0a383a68fd3a98f0d74ee906bc432197005f231a895d43702')
PREVIOUS['utide-first-contact-email'].add('3ca996b10bed401ee519a0546bb5bd0f82b9ab26749cce05293341d2d8787177')
PREVIOUS['utide-inquiry-reply'].add('d0a3334da03477c6836d9a6148762b55c5668f59351422a88fedfdf61d4ce4b1')
PREVIOUS['utide-first-contact-email'].add('57b0143aee9bd75d6e798b7b215c19ca9b3736cb746f6c747cd8d3282eadb4cc')
PREVIOUS['utide-inquiry-reply'].add('7fbe08c6afe7fb842b0552aed8bd87f6c8e62d4a26b26dd22d7bdb5437081c79')
RESEARCH_PREVIOUS='bbe97a50cc6de6d72ff275e7e8a66f7a37b9072a073073ae90fbe7890b298d16'

def build_plan(workspace):
    workspace=Path(workspace).resolve()
    plan={}
    for skill,known in PREVIOUS.items():
        name=f'skills/{skill}/SKILL.md'
        target=workspace/name
        if not target.is_file(): raise ValueError('缺少已部署邮件Skill，请先核对工作区及参考资料：'+name)
        if target.is_symlink() or not target.resolve().is_relative_to(workspace): raise ValueError('Skill路径指向工作区之外，停止。')
        before=target.read_bytes()
        after=(ROOT/'openclaw-handoff/workspace/wecom-crm'/name).read_bytes()
        if before==after: continue
        if hashlib.sha256(before.replace(b'\r\n',b'\n')).hexdigest() not in known:
            raise ValueError('现有Skill不是已核对版本，请人工合并，未修改：'+name)
        plan[name]=after
    name='skills/utide-company-research/SKILL.md'
    target=workspace/name
    if target.is_symlink() or not target.resolve().is_relative_to(workspace):raise ValueError('调查Skill路径超出工作区。')
    after=(ROOT/'openclaw-handoff/workspace/wecom-crm'/name).read_bytes()
    if target.exists() and target.read_bytes()!=after:
        if hashlib.sha256(target.read_bytes().replace(b'\r\n',b'\n')).hexdigest()!=RESEARCH_PREVIOUS:
            raise ValueError('调查Skill存在自定义内容，停止覆盖。')
        plan[name]=after
    if not target.exists():plan[name]=after
    return plan

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workspace',required=True)
    p.add_argument('--apply',action='store_true')
    p.add_argument('--backup-root')
    a=p.parse_args();workspace=Path(a.workspace).resolve()
    plan=build_plan(workspace)
    if not plan: print('同版邮件Skill已存在，未修改。');return
    if not a.apply: print('邮件Skill可升级，仅检查，未修改：'+', '.join(plan));return
    if not a.backup_root: p.error('应用前必须指定 --backup-root。')
    backup=Path(a.backup_root)/('mail-skills-before-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    for name in plan:(workspace/name).parent.mkdir(parents=True,exist_ok=True)
    apply_plan(workspace,plan,backup,lambda data:None)
    print('邮件Skill已备份升级；参考资料保留。备份：'+str(backup))

if __name__=='__main__': main()
