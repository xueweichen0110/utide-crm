"""Strict staging-only planner; preserve unrelated API and sync source functions."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def digest(data):return hashlib.sha256(data.replace(b'\r\n',b'\n')).hexdigest()

def plan(root,group):
    root=Path(root).resolve();changes={}
    manifest=json.loads((ROOT/'MANIFEST.json').read_text())[group]
    for name,item in manifest.items():
        target=root/name
        if target.is_symlink() or not target.resolve().is_relative_to(root):raise ValueError('Unsafe target: '+name)
        if item.get('mode')=='functions':continue
        data=(ROOT/item['source']).read_bytes()
        if digest(data)!=item['after']:raise ValueError('Payload mismatch: '+name)
        if target.exists():
            before=digest(target.read_bytes())
            if before==item['after']:continue
            if before not in item['accepted']:raise ValueError('Unknown baseline, stop for review: '+name)
        elif not item.get('allow_create'):raise ValueError('Missing prerequisite: '+name)
        if name.endswith('.py'):compile(data,name,'exec')
        changes[name]=data
    if group=='backend':
        spec=importlib.util.spec_from_file_location('crm_r13_functions',ROOT/'function_patch.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        changes.update(module.plan(root,ROOT/'FUNCTIONS.json'))
    return changes

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True)
    p.add_argument('--group',choices=['backend','channel','tools'],required=True);p.add_argument('--apply',action='store_true')
    a=p.parse_args();changes=plan(a.root,a.group)
    print(json.dumps({'mode':'apply' if a.apply else 'preview','files':list(changes)}))
    if a.apply:
        for name,data in changes.items():
            target=Path(a.root)/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
