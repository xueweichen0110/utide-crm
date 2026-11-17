"""Two exact overlays: preserve running hotfixes, then apply guard changes."""
import argparse
import hashlib
import json
from pathlib import Path

def digest(data):return hashlib.sha256(data.replace(b'\r\r\n',b'\n').replace(b'\r\n',b'\n')).hexdigest()

def plan(root,package,phase):
    spec=json.loads((package/'MANIFEST.json').read_text())['phases'][phase]
    changes={}
    for name,item in spec.items():
        target=root/name;source=package/'payload'/phase/name
        if not target.resolve().is_relative_to(root.resolve()) or target.is_symlink():raise ValueError('Unsafe target: '+name)
        data=source.read_bytes()
        if digest(data)!=item['after']:raise ValueError('Payload mismatch: '+name)
        exists=target.exists()
        current=digest(target.read_bytes()) if exists else None
        if current==item['after']:continue
        if current!=item['before']:raise ValueError('Unknown '+phase+' baseline: '+name)
        if not exists and not item.get('allow_create'):raise ValueError('Missing prerequisite: '+name)
        if name.endswith('.py'):compile(data,name,'exec')
        changes[target]=data
    return changes

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root',required=True)
    parser.add_argument('--phase',choices=['baseline','guard'],required=True);parser.add_argument('--apply',action='store_true')
    args=parser.parse_args();changes=plan(Path(args.root),Path(__file__).resolve().parent,args.phase)
    if args.apply:
        for target,data in changes.items():
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
    print(json.dumps({'phase':args.phase,'files':len(changes),'applied':args.apply}))
