"""Exact function-level patches preserve unrelated API and mail changes."""
import ast,hashlib,json
from pathlib import Path

def fingerprint(node):return hashlib.sha256(ast.dump(node,include_attributes=False).encode()).hexdigest()
def functions(source):return {node.name:node for node in ast.parse(source).body if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef))}
def segment(source,node):return '\n'.join(source.splitlines()[min([node.lineno]+[d.lineno for d in node.decorator_list])-1:node.end_lineno])+'\n'

def plan(root,manifest_path):
    root=Path(root).resolve();spec=json.loads(Path(manifest_path).read_text(encoding='utf-8'));changes={}
    for name,patches in spec.items():
        relative=Path(name)
        if relative.is_absolute() or '..' in relative.parts:raise ValueError('Unsafe function patch path')
        target=root/relative
        if target.is_symlink() or not target.resolve().is_relative_to(root):raise ValueError('Unsafe function patch target')
        source=target.read_text(encoding='utf-8');nodes=functions(source);replacements=[];additions=[]
        for function,item in patches.items():
            replacement=item['source'];new=functions(replacement).get(function)
            if not new or fingerprint(new)!=item['after']:raise ValueError('Function payload checksum mismatch: '+function)
            current=nodes.get(function)
            if current and fingerprint(current)==item['after']:continue
            if not current:
                if not item.get('allow_create'):raise ValueError('Missing prerequisite function: '+function)
                additions.append(replacement);continue
            if fingerprint(current) not in item['accepted']:raise ValueError('Unknown function baseline: '+name+':'+function)
            start=min([current.lineno]+[d.lineno for d in current.decorator_list])-1
            replacements.append((start,current.end_lineno,replacement.splitlines()))
        lines=source.splitlines()
        for start,end,replacement in sorted(replacements,reverse=True):lines[start:end]=replacement
        updated='\n'.join(lines)+'\n'
        if additions:updated+='\n'+'\n'.join(additions)
        if replacements or additions:
            compile(updated,name,'exec');changes[name]=updated.encode()
    return changes
