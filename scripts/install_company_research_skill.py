"""Update only the reviewed company research Skill, backing up each workspace."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import shutil

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--workspace',action='append',required=True)
    parser.add_argument('--apply',action='store_true');parser.add_argument('--backup-root',default='/root/utide-mail-backups')
    args=parser.parse_args();root=Path(__file__).resolve().parents[1]
    entry=json.loads((root/'company-skill-manifest.json').read_text());data=(root/'company-research-SKILL.md').read_bytes()
    if hashlib.sha256(data).hexdigest()!=entry['after']:raise SystemExit('Skill payload mismatch')
    plans=[]
    for workspace in args.workspace:
        folder=Path(workspace).resolve();path=folder/'skills/utide-company-research/SKILL.md'
        if path.is_symlink() or not path.resolve().is_relative_to(folder):raise SystemExit('Unsafe Skill path')
        old=path.read_bytes()
        if old==data:continue
        digest=hashlib.sha256(old.replace(b'\r\n',b'\n')).hexdigest()
        if digest not in entry['accepted']:raise SystemExit('Unknown company Skill; stopped without changes: '+str(path))
        plans.append((path,old))
    if not args.apply:print('Company Skill baselines checked; preview only');return
    for path,old in plans:
        if path.read_bytes()!=old:raise SystemExit('Skill changed; stopped')
    backup=Path(args.backup_root)/('company-research-skills-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir(parents=True,mode=0o700)
    for index,(path,old) in enumerate(plans):
        shutil.copy2(path,backup/(str(index)+'-'+path.parents[2].name+'-SKILL.md'))
    for path,old in plans:
        temp=path.with_name('SKILL.md.company.tmp')
        with temp.open('xb') as stream:stream.write(data)
        temp.replace(path)
    print('Company Skill updated; backup: '+str(backup))

if __name__=='__main__':main()
