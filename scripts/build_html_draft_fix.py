"""Backend + two small Skill changes on frozen usage-compact-r1; no rebuild of old releases."""
import hashlib
import json
from pathlib import Path
from scripts.build_mail_usage_compact import ROOT, baseline as usage_baseline, read_tar, digest
from scripts.build_unified_mail_package import archive_bytes

NAME='utide-mail-html-draft-20261026-r2'
TAG='20261026-html-draft-r1'
BASE='utide-mail-usage-compact-20261026-r1'


def baseline():
    old=usage_baseline();old.update(read_tar(BASE));return old


def payload():
    old=baseline()
    changed=('app/mail/pilot.py','app/mail/draft_merge.py','app/mail/draft_html.py','app/mail/draft_recovery.py')
    guards=(*changed,'app/api.py','app/agent/exhibitors.py','app/mail/batch.py','app/mail/batch_generation.py')
    files={name:(ROOT/name).read_bytes() for name in changed}
    files['backend-manifest.json']=json.dumps({name:{'before':digest(old[name]) if name in old else None,
        'after':digest(files.get(name,old.get(name,b'')))} for name in guards},indent=2).encode()
    runtime=json.loads(old['RUNTIME_TESTS.json'])
    resources=['tests/test_draft_html.py','tests/test_draft_recovery.py','tests/test_mail_draft_merge.py']
    runtime['modules']+=['tests.test_draft_html','tests.test_draft_recovery']
    runtime['required_files']=list(dict.fromkeys(runtime['required_files']+resources))
    files['RUNTIME_TESTS.json']=json.dumps(runtime,indent=2).encode()
    files['runtime-overrides.json']=json.dumps(['RUNTIME_TESTS.json',*resources]).encode()
    for name in resources:files[name]=(ROOT/name).read_bytes()
    files['apply_backend.py']=old['apply_backend.py'].replace(
        b'Usage metrics applied; v5 and draft identity fix preserved',
        b'HTML draft recovery applied; v5, usage metrics and compact Skill preserved')
    files['Dockerfile.backend']=b'ARG BASE_IMAGE\nFROM ${BASE_IMAGE}\nCOPY . /opt/utide-html-draft/\nRUN python /opt/utide-html-draft/apply_backend.py\n'
    prepare=old['scripts/prepare_mail_acceptance_fix.py'].replace(
        b'20261026-usage-compact-r1',TAG.encode()).replace(b'20261026-draft-identity-r1',b'20261026-usage-compact-r1')
    old_guard=b"if current not in (image,f'utide-mail-{kind}:20261026-usage-compact-r1-{environment}'):\n"
    new_guard=(b"if current not in (image,f'utide-mail-{kind}:20261026-usage-compact-r1-{environment}',"
               b"f'utide-mail-{kind}:20261026-v5-r4-{environment}'):\n")
    if prepare.count(old_guard)!=1:raise ValueError('HTML deployment image guard changed')
    files['scripts/prepare_mail_acceptance_fix.py']=prepare.replace(old_guard,new_guard)
    for name in ('scripts/install_html_mail_skills.py','scripts/patch_wecom_ui.py','scripts/mail_operations.py',
                 'scripts/diagnose_live_draft_headers.py','docs/html-draft-deploy-20261026.md',
                 'docs/superpowers/plans/2026-10-26-html-draft-recovery.md'):
        files[name]=(ROOT/name).read_bytes()
    files['scripts/__init__.py']=b''
    manifest={}
    for skill in ('utide-first-contact-email','utide-inquiry-reply'):
        name='skills/'+skill+'/SKILL.md';source='openclaw-handoff/workspace/wecom-crm/'+name
        files[source]=(ROOT/source).read_bytes()
        manifest[name]={'before':hashlib.sha256(old[source].replace(b'\r\n',b'\n')).hexdigest(),
                        'after':hashlib.sha256(files[source].replace(b'\r\n',b'\n')).hexdigest()}
    files['skill-manifest.json']=json.dumps(manifest,indent=2).encode()
    files['README.md']=files['docs/html-draft-deploy-20261026.md']
    files['RELEASE.json']=json.dumps({'release':NAME,'base':BASE,'image_tag':TAG,'server_deployed':False,
        'changes':list(changed),'scope':'HTML-preserving recovery of uniquely verified signature-appended drafts'},indent=2).encode()
    files['SHA256SUMS']=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n' for name,data in sorted(files.items())).encode()
    return files


def build():
    files=payload();output=ROOT/'dist'/(NAME+'.tar.gz')
    with output.open('xb') as stream:stream.write(archive_bytes({NAME+'/'+n:d for n,d in files.items()}))
    Path(str(output)+'.sha256').write_text(hashlib.sha256(output.read_bytes()).hexdigest()+'  '+output.name+'\n',encoding='ascii')
    print(json.dumps({'output':str(output),'files':len(files)}))


if __name__=='__main__':build()
