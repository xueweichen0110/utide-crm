"""Freeze usage metrics + progressive mail Skill loading over draft-identity-r1."""
import hashlib
import json
from pathlib import Path
import re
import tarfile
import zipfile

from scripts.build_draft_identity_fix import APPLY
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-mail-usage-compact-20261026-r1'
TAG='20261026-usage-compact-r1'
BASE='utide-mail-draft-identity-20261026-r1'
V3='utide-mail-acceptance-fix-20261024-v3-r1'
SKILL_ROOT='openclaw-handoff/workspace/wecom-crm/skills/'


def digest(data):
    return hashlib.sha256(data.replace(b'\r\r\n',b'\n').replace(b'\r\n',b'\n')).hexdigest()


def checked(path):
    if hashlib.sha256(path.read_bytes()).hexdigest()!=Path(str(path)+'.sha256').read_text().split()[0]:
        raise ValueError('Frozen input checksum mismatch: '+path.name)
    return path


def read_tar(name):
    with tarfile.open(checked(ROOT/'dist'/(name+'.tar.gz'))) as archive:
        return {'/'.join(m.name.split('/')[1:]):archive.extractfile(m).read() for m in archive if m.isfile()}


def baseline():
    old=read_tar(V3);old.update(read_tar(BASE))
    source=checked(ROOT/'dist/utide-development-source-20261024-v5-r2.zip')
    with zipfile.ZipFile(source) as archive:
        old['app/agent/exhibitors.py']=archive.read('utide-development-source-20261024-v5-r2/app/agent/exhibitors.py')
    return old


def payload():
    old=baseline()
    changed=('app/agent/exhibitors.py','app/mail/batch.py','app/mail/batch_generation.py')
    guards=(*changed,'app/mail/pilot.py','app/mail/draft_merge.py','app/api.py')
    files={name:(ROOT/name).read_bytes() for name in changed}
    files['backend-manifest.json']=json.dumps({name:{'before':digest(old[name]),
        'after':digest(files.get(name,old[name]))} for name in guards},indent=2).encode()
    runtime=json.loads(old['RUNTIME_TESTS.json'])
    runtime['modules'].append('tests.test_mail_generation_usage')
    runtime['required_files']+=['tests/test_mail_generation_usage.py','scripts/summarize_mail_generation_usage.py']
    files['RUNTIME_TESTS.json']=json.dumps(runtime,indent=2).encode()
    overrides=['RUNTIME_TESTS.json','tests/test_mail_generation_usage.py','scripts/summarize_mail_generation_usage.py']
    files['runtime-overrides.json']=json.dumps(overrides).encode()
    for name in overrides[1:]:files[name]=(ROOT/name).read_bytes()
    apply=APPLY.replace('from pathlib import Path','from pathlib import Path\ndef normalized_hash(data):return hashlib.sha256(data.replace(b"\\r\\r\\n",b"\\n").replace(b"\\r\\n",b"\\n")).hexdigest()')
    apply=apply.replace('hashlib.sha256(target.read_bytes()).hexdigest()','normalized_hash(target.read_bytes())')
    apply=apply.replace('Draft identity increment applied; existing v5 features preserved',
                        'Usage metrics applied; v5 and draft identity fix preserved')
    files['apply_backend.py']=apply.encode()
    files['Dockerfile.backend']=b'ARG BASE_IMAGE\nFROM ${BASE_IMAGE}\nCOPY . /opt/utide-usage-compact/\nRUN python /opt/utide-usage-compact/apply_backend.py\n'
    prepare=(ROOT/'scripts/prepare_mail_acceptance_fix.py').read_text(encoding='utf-8')
    prepare,count=re.subn(r"choices=\('20261024-acceptance-v1'.*?default='20261024-acceptance-v1'",
        "choices=('"+TAG+"',),default='"+TAG+"'",prepare,count=1,flags=re.S)
    if count!=1:raise ValueError('Prepare CLI baseline changed')
    prepare,count=re.subn(r'if current not in \(image,.*?\):',
        "if current not in (image,f'utide-mail-{kind}:20261026-draft-identity-r1-{environment}'):",
        prepare,count=1,flags=re.S)
    if count!=1:raise ValueError('Prepare image guard changed')
    files['scripts/prepare_mail_acceptance_fix.py']=prepare.encode()
    for name in ('scripts/mail_operations.py','scripts/patch_wecom_ui.py',
                 'scripts/install_compact_mail_skill.py','tests/test_mail_compact_skill.py',
                 'docs/mail-generation-usage.md','docs/mail-usage-compact-deploy-20261026.md'):
        files[name]=(ROOT/name).read_bytes()
    files['scripts/__init__.py']=b''
    for skill in ('utide-first-contact-email',):
        name=SKILL_ROOT+skill+'/SKILL.md';files[name]=(ROOT/name).read_bytes()
    name=SKILL_ROOT+'utide-first-contact-email/references/sales-workflow.md'
    files[name]=(ROOT/name).read_bytes()
    files['README.md']=files['docs/mail-usage-compact-deploy-20261026.md']
    previous=read_tar(V3)[SKILL_ROOT+'utide-first-contact-email/SKILL.md'].decode('utf-8').replace('\r\n','\n')
    current=files[SKILL_ROOT+'utide-first-contact-email/SKILL.md'].decode('utf-8')
    files['RELEASE.json']=json.dumps({'release':NAME,'image_tag':TAG,'base':BASE,
        'scope':'usage-metrics-and-compact-mail-skill','server_deployed':False,
        'skill_characters':{'before':len(previous),'after':len(current),
            'reduction_percent':round((1-len(current)/len(previous))*100,1)},
        'note':'Character reduction is not a measured token or invoice reduction.'},indent=2).encode()
    files['SHA256SUMS']=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n'
                                for name,data in sorted(files.items())).encode()
    return files


def build():
    files=payload();output=ROOT/'dist'/(NAME+'.tar.gz')
    with output.open('xb') as stream:stream.write(archive_bytes({NAME+'/'+n:d for n,d in files.items()}))
    Path(str(output)+'.sha256').write_text(hashlib.sha256(output.read_bytes()).hexdigest()+'  '+output.name+'\n',encoding='ascii')
    print(json.dumps({'output':str(output),'files':len(files),'release':json.loads(files['RELEASE.json'])}))


if __name__=='__main__':build()
