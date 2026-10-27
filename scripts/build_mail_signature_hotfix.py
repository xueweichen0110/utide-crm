"""Build a minimal exact-server-source overlay. Does not package unrelated refactors."""
import ast
import hashlib
import json
from pathlib import Path
import tarfile
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-mail-signature-hotfix-20261024-v1'


def text(data):
    return data.decode('utf-8').replace('\r\r\n','\n').replace('\r\n','\n')


def function(source,name):
    node=next(n for n in ast.parse(source).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==name)
    return '\n'.join(source.splitlines()[node.lineno-1:node.end_lineno])+'\n'


def replace_function(source,name,replacement):
    old=function(source,name)
    if source.count(old)!=1: raise ValueError('Function anchor not unique: '+name)
    return source.replace(old,replacement,1)


def payload(archive_path):
    names=['app/mail/setup.py','app/mail/pilot.py','app/mail/batch.py','app/mail/setup_api.py','scripts/bind_mail_account.py']
    with tarfile.open(archive_path) as archive:
        original={name:archive.extractfile(name).read() for name in names}
    files={};source={name:text(data) for name,data in original.items()}
    current=(ROOT/'app/mail/setup.py').read_text(encoding='utf-8')
    setup=replace_function(source['app/mail/setup.py'],'save_account',function(current,'save_account')+'\n'+function(current,'save_credentials'))
    setup=replace_function(setup,'signature_pair',function(current,'signature_pair'))
    files['app/mail/setup.py']=setup.encode()
    pilot=source['app/mail/pilot.py']
    old="        signature_text = self.signature_loader(p.userid) or ''\n        payload['body'] = data['body'].rstrip() + ('\\n\\n' + signature_text if signature_text else '')"
    if pilot.count(old)!=1: raise ValueError('Unknown signature append source')
    files['app/mail/pilot.py']=pilot.replace(old,"        payload['body'] = data['body'].rstrip()",1).encode()
    batch=source['app/mail/batch.py']
    old=" | {'signature':signature(actor)}"
    if batch.count(old)!=1: raise ValueError('Unknown binding hash source')
    batch=batch.replace(old,'',1).replace('    from app.mail.pilot import signature\n','')
    files['app/mail/batch.py']=batch.encode()
    web=source['app/mail/setup_api.py']
    web=replace_function(web,'security_headers',"async def security_headers(request, call_next):\n    return JSONResponse({'error':'网页绑定已停用，请联系管理员在服务器终端绑定邮箱。'}, status_code=410)\n")
    files['app/mail/setup_api.py']=web.encode()
    files['scripts/bind_mail_account.py']=(ROOT/'scripts/bind_mail_account.py').read_bytes()
    for name,data in files.items(): compile(data,name,'exec')
    manifest={name:{'before':hashlib.sha256(original[name]).hexdigest(),'after':hashlib.sha256(files[name]).hexdigest()} for name in names}
    return files,manifest


INSTALLER='''import argparse,hashlib,json
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args()
base=Path(__file__).resolve().parent;root=Path(a.root).resolve()
manifest=json.loads((base/'manifest.json').read_text());plan={}
for name,hashes in manifest.items():
 target=root/name;new=(base/'payload'/name).read_bytes()
 if target.is_symlink() or not target.resolve().is_relative_to(root):raise SystemExit('Unsafe target: '+name)
 if hashlib.sha256(new).hexdigest()!=hashes['after']:raise SystemExit('Payload checksum mismatch: '+name)
 old=target.read_bytes();digest=hashlib.sha256(old).hexdigest()
 if digest==hashes['after']:continue
 if digest!=hashes['before']:raise SystemExit('Server source differs; no files changed: '+name)
 compile(new,name,'exec');plan[name]=(old,new)
if a.apply:
 done=[]
 try:
  for name,(old,new) in plan.items():(root/name).write_bytes(new);done.append(name)
 except BaseException:
  for name in reversed(done):(root/name).write_bytes(plan[name][0])
  raise
print(json.dumps({'mode':'applied' if a.apply else 'preview','files':list(plan)}))
'''


def build(archive_path):
    overlay,manifest=payload(archive_path)
    files={'payload/'+name:data for name,data in overlay.items()}
    files['manifest.json']=json.dumps(manifest,indent=2).encode()
    files['apply.py']=INSTALLER.encode()
    files['Dockerfile']=b'ARG BASE_IMAGE\nFROM ${BASE_IMAGE}\nCOPY . /tmp/utide-signature-hotfix/\nRUN python /tmp/utide-signature-hotfix/apply.py --root /app --apply\n'
    for name in ('test_mail_pilot.py','test_mail_batch.py','test_mail_terminal_binding.py','test_mail_standalone.py'):
        data=(ROOT/'tests'/name).read_text(encoding='utf-8')
        # Company subject labels are outside this signature-only release.
        if name=='test_mail_standalone.py':
            tree=ast.parse(data);node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='test_company_labels_blank_recipient_and_old_signature_is_ignored')
            lines=data.splitlines(keepends=True);data=''.join(lines[:node.lineno-1]+lines[node.end_lineno:])
        files['tests/'+name]=data.encode()
    files['tests/__init__.py']=b''
    files['README.md']=(ROOT/'docs/mail-signature-hotfix-deploy-20261024.md').read_bytes()
    files['SHA256SUMS']=''.join(f'{hashlib.sha256(v).hexdigest()}  {n}\n' for n,v in sorted(files.items())).encode()
    out=ROOT/'dist'/(NAME+'.tar.gz')
    with out.open('xb') as stream: stream.write(archive_bytes({NAME+'/'+n:v for n,v in files.items()}))
    out.with_suffix(out.suffix+'.sha256').write_text(hashlib.sha256(out.read_bytes()).hexdigest()+'  '+out.name+'\n',encoding='ascii')
    print(out)


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--server-source',required=True);a=p.parse_args();build(a.server_source)
