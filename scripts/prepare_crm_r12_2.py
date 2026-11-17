"""Strict offline staging only. No Docker, database, restart or remote access."""
import argparse,hashlib,json
from pathlib import Path

ROOT=Path(__file__).resolve().parent
def digest(data):return hashlib.sha256(data.replace(b'\r\n',b'\n')).hexdigest()

def plan(root,group):
    root=Path(root).resolve();changes={}
    for name,item in json.loads((ROOT/'MANIFEST.json').read_text())[group].items():
        dest=root/name
        if not dest.resolve().is_relative_to(root):raise ValueError('Unsafe target')
        data=(ROOT/item['source']).read_bytes()
        if digest(data)!=item['after']:raise ValueError('Payload mismatch: '+name)
        before=dest.read_bytes()
        if digest(before)==item['after']:continue
        if digest(before) not in item['accepted']:raise ValueError('Unknown baseline; stop for review: '+name)
        if name.endswith('.py'):compile(data,name,'exec')
        changes[name]=data
    return changes

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',required=True);p.add_argument('--group',choices=['backend','channel','tools'],required=True)
    p.add_argument('--apply',action='store_true');a=p.parse_args()
    changes=plan(a.root,a.group)
    print(json.dumps({'mode':'apply' if a.apply else 'preview','files':list(changes)}))
    if a.apply:
        # Caller supplies an exported staging copy; original runtime remains untouched.
        for name,data in changes.items():(Path(a.root)/name).write_bytes(data)
if __name__=='__main__':main()
