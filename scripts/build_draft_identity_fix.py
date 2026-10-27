"""Freeze a backend-only increment over the shipped v5 + acceptance-v3 image."""
import hashlib
import json
from pathlib import Path
import tarfile

from scripts.build_unified_mail_package import archive_bytes

ROOT = Path(__file__).resolve().parents[1]
NAME = 'utide-mail-draft-identity-20261026-r1'
TAG = '20261026-draft-identity-r1'
BASE = 'utide-mail-acceptance-fix-20261024-v3-r1'
APPLY = '''import argparse,hashlib,json,shutil
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--root',default='/app');p.add_argument('--runtime-root',default='/opt/utide-v5');a=p.parse_args()
base=Path(__file__).resolve().parent;root=Path(a.root).resolve();runtime=Path(a.runtime_root).resolve();plan={}
for line in (base/'SHA256SUMS').read_text().splitlines():
 digest,name=line.split('  ',1);source=base/name
 if source.is_symlink() or not source.resolve().is_relative_to(base):raise SystemExit('Unsafe source')
 if hashlib.sha256(source.read_bytes()).hexdigest()!=digest:raise SystemExit('Package mismatch: '+name)
for name,m in json.loads((base/'backend-manifest.json').read_text()).items():
 target=root/name
 if target.is_symlink() or not target.resolve().is_relative_to(root):raise SystemExit('Unsafe target')
 current=hashlib.sha256(target.read_bytes()).hexdigest() if target.is_file() else None
 if current not in (m['before'],m['after']):raise SystemExit('Unknown backend baseline: '+name)
 if m['before']!=m['after']:
  data=(base/name).read_bytes();compile(data,name,'exec');plan[target]=data
for name in json.loads((base/'runtime-overrides.json').read_text()):
 target=runtime/name
 if target.is_symlink() or not target.resolve().is_relative_to(runtime):raise SystemExit('Unsafe runtime target')
 if not runtime.is_dir():raise SystemExit('Runtime test directory missing')
 plan[target]=(base/name).read_bytes()
for target,data in plan.items():target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
print('Draft identity increment applied; existing v5 features preserved')
'''


def payload():
    archive = ROOT/'dist'/(BASE+'.tar.gz')
    expected = archive.with_suffix('.gz.sha256').read_text().split()[0]
    if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        raise ValueError('Frozen base checksum mismatch')
    with tarfile.open(archive) as stream:
        old = {'/'.join(m.name.split('/')[1:]): stream.extractfile(m).read()
               for m in stream if m.isfile()}
    updates = ['app/mail/pilot.py', 'tests/test_mail_pilot.py', 'tests/test_mail_draft_identity.py']
    files = {name: (ROOT/name).read_bytes() for name in updates}
    guards = ('app/mail/pilot.py', 'app/mail/draft_merge.py', 'app/api.py')
    files['backend-manifest.json'] = json.dumps({name: {
        'before': hashlib.sha256(old[name]).hexdigest(),
        'after': hashlib.sha256(files.get(name, old[name])).hexdigest()}
        for name in guards}, indent=2).encode()
    runtime = json.loads(old['RUNTIME_TESTS.json'])
    runtime['modules'].append('tests.test_mail_draft_identity')
    runtime['required_files'].append('tests/test_mail_draft_identity.py')
    files['RUNTIME_TESTS.json'] = json.dumps(runtime, indent=2).encode()
    files['runtime-overrides.json'] = json.dumps(['RUNTIME_TESTS.json', *updates[1:]]).encode()
    files['apply_backend.py'] = APPLY.encode()
    files['Dockerfile.backend'] = b'ARG BASE_IMAGE\nFROM ${BASE_IMAGE}\nCOPY . /opt/utide-draft-identity/\nRUN python /opt/utide-draft-identity/apply_backend.py\n'
    prepare = (ROOT/'scripts/prepare_mail_acceptance_fix.py').read_text(encoding='utf-8')
    prepare = prepare.replace("choices=('20261024-acceptance-v1',", "choices=('"+TAG+"','20261024-acceptance-v1',")
    prepare = prepare.replace("f'utide-mail-{kind}:20261024-acceptance-v2-{environment}'):",
                              "f'utide-mail-{kind}:20261024-acceptance-v2-{environment}',\n                               f'utide-mail-{kind}:20261024-acceptance-v3-{environment}'):")
    files['scripts/prepare_mail_acceptance_fix.py'] = prepare.encode()
    files['scripts/mail_operations.py'] = (ROOT/'scripts/mail_operations.py').read_bytes()
    files['scripts/__init__.py'] = b''
    files['README.md'] = (ROOT/'docs/draft-identity-deploy-20261026.md').read_bytes()
    files['docs/draft-identity-fix-20261026.md'] = (ROOT/'docs/draft-identity-fix-20261026.md').read_bytes()
    files['scripts/build_draft_identity_fix.py'] = Path(__file__).read_bytes()
    files['RELEASE.json'] = json.dumps({'release': NAME, 'image_tag': TAG,
        'base': BASE, 'scope': 'backend-only', 'server_deployed': False}, indent=2).encode()
    files['SHA256SUMS'] = ''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n'
                                for name, data in sorted(files.items())).encode()
    return files


def build():
    files = payload()
    output = ROOT/'dist'/(NAME+'.tar.gz')
    with output.open('xb') as stream:
        stream.write(archive_bytes({NAME+'/'+name: data for name, data in files.items()}))
    output.with_suffix('.gz.sha256').write_text(hashlib.sha256(output.read_bytes()).hexdigest()+
                                               '  '+output.name+'\n', encoding='ascii')
    print(json.dumps({'output': str(output), 'files': len(files)}))


if __name__ == '__main__':
    build()
