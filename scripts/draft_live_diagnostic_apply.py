"""Compile and check all exact snippets before writing any target."""
import argparse
import json
from pathlib import Path


def plan(root, patches):
    changes={}
    for item in patches:
        target=(root/item['path']).resolve()
        if not target.is_relative_to(root.resolve()) or (root/item['path']).is_symlink():
            raise ValueError('Unsafe target')
        source=changes.get(target,target.read_text(encoding='utf-8-sig'))
        if item['after'] in source:continue
        if source.count(item['before'])!=1:raise ValueError('Unknown code baseline: '+item['path'])
        changes[target]=source.replace(item['before'],item['after'],1)
    for target,source in changes.items():compile(source,str(target),'exec')
    return changes


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--apply',action='store_true');a=p.parse_args()
    changes=plan(a.root,json.loads(Path(__file__).with_name('patches.json').read_text(encoding='utf-8')))
    if a.apply:
        for target,source in changes.items():target.write_text(source,encoding='utf-8')
    print(json.dumps(dict(checked=True,files=len(changes),applied=a.apply)))
