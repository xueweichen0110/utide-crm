"""Freeze the same acceptance fix for both v5-r1 environments; no live configuration."""
import hashlib
import json
from pathlib import Path
import tarfile
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-mail-acceptance-fix-20261024-v1'
BACKEND=('app/mail/pilot.py','app/mail/batch_xlsx.py','app/mail/batch.py')

APPLY='''import hashlib,json,shutil
from pathlib import Path
base=Path(__file__).resolve().parent;root=Path('/app');manifest=json.loads((base/'backend-manifest.json').read_text())
plan={}
for name,m in manifest.items():
 target=root/name;data=(base/name).read_bytes()
 if target.is_symlink() or not target.resolve().is_relative_to(root):raise SystemExit('Unsafe backend target')
 if hashlib.sha256(data).hexdigest()!=m['after']:raise SystemExit('Package mismatch: '+name)
 if hashlib.sha256(target.read_bytes()).hexdigest() not in (m['before'],m['after']):raise SystemExit('Not reviewed v5-r1 baseline: '+name)
 compile(data,name,'exec');plan[target]=data
for target,data in plan.items():target.write_bytes(data)
runtime=Path('/opt/utide-v5')
for name in json.loads((base/'runtime-overrides.json').read_text()):
 target=runtime/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(base/name,target)
print('Acceptance backend and test resources applied; no database or credentials changed')
'''


def build():
    with tarfile.open(ROOT/'dist/utide-mail-release-20261024-v5-r1.tar.gz') as archive:
        files={'/'.join(m.name.split('/')[1:]):archive.extractfile(m).read()
            for m in archive.getmembers() if m.isfile()}
    old={name:files[name] for name in BACKEND}
    updates=[*BACKEND,'modules/wecom_entry/runtime/entry.mjs','modules/wecom_entry/runtime/AGENTS.fragment.md',
        'modules/wecom_entry/tools/install_rules.py','modules/wecom_entry/tools/patch_channel.py',
        'modules/wecom_entry/tools/install_mail_skills.py','scripts/diagnose_mail_acceptance.py',
        'scripts/mail_operations.py','scripts/prepare_mail_acceptance_fix.py',
        'tests/test_mail_pilot.py','tests/test_mail_batch_xlsx.py','tests/test_mail_batch.py',
        'tests/test_mail_acceptance_diagnostics.py','tests/test_mail_turn_guard.mjs',
        'utide-crm-tools/src/index.ts','utide-crm-tools/src/index.test.ts','utide-crm-tools/dist/index.js',
        'utide-crm-tools/dist/index.d.ts','utide-crm-tools/dist/index.test.js','utide-crm-tools/package.json',
        'utide-crm-tools/package-lock.json','utide-crm-tools/openclaw.plugin.json',
        'utide-crm-tools/turn-guard.mjs','utide-crm-tools/turn-guard.d.mts',
        'docs/mail-acceptance-fix-20261024.md','docs/mail-optimization-handoff-20261023.md',
        'scripts/build_mail_acceptance_fix.py']
    updates += ['openclaw-handoff/workspace/wecom-crm/skills/'+name+'/SKILL.md'
        for name in ('utide-first-contact-email','utide-inquiry-reply','utide-company-research')]
    for name in updates:files[name]=(ROOT/name).read_bytes()
    files['backend-manifest.json']=json.dumps({name:{'before':hashlib.sha256(old[name]).hexdigest(),
        'after':hashlib.sha256(files[name]).hexdigest()} for name in BACKEND},indent=2).encode()
    files['apply_backend.py']=APPLY.encode()
    files['Dockerfile.backend']=b'ARG BASE_IMAGE\nFROM ${BASE_IMAGE}\nCOPY . /opt/utide-acceptance-fix/\nRUN python /opt/utide-acceptance-fix/apply_backend.py\n'
    runtime=json.loads(files['RUNTIME_TESTS.json'])
    runtime['modules'].append('tests.test_mail_acceptance_diagnostics')
    runtime['required_files']+=['tests/test_mail_acceptance_diagnostics.py','scripts/diagnose_mail_acceptance.py']
    files['RUNTIME_TESTS.json']=json.dumps(runtime,indent=2).encode()
    overrides=['RUNTIME_TESTS.json','scripts/diagnose_mail_acceptance.py',
        'tests/test_mail_pilot.py','tests/test_mail_batch_xlsx.py','tests/test_mail_batch.py','tests/test_mail_acceptance_diagnostics.py']
    files['runtime-overrides.json']=json.dumps(overrides).encode()
    for name in list(files):
        if name.startswith('plugin/'):del files[name]
    pluginfiles=['package.json','openclaw.plugin.json','dist/index.js','bridge-routing.mjs','bridge-routing.d.mts',
        'save-grant.mjs','save-grant.d.mts','turn-guard.mjs','turn-guard.d.mts','README.md','DEPLOYMENT-NOTES.zh-CN.md']
    files['plugin/openclaw-plugin-utide-crm-tools-0.1.7.tgz']=archive_bytes({
        'package/'+name:(ROOT/'utide-crm-tools'/name).read_bytes() for name in pluginfiles})
    files['README.md']=files['docs/mail-acceptance-fix-20261024.md']
    files['RELEASE.json']=json.dumps({'release':NAME,'plugin':'0.1.7','status':'local-tested-server-acceptance-pending',
        'environments':['test','production'],'backend_changed_files':list(BACKEND)},indent=2).encode()
    files['SHA256SUMS']=''.join(hashlib.sha256(v).hexdigest()+'  '+k+'\n' for k,v in sorted(files.items()) if k!='SHA256SUMS').encode()
    output=ROOT/'dist'/(NAME+'.tar.gz')
    with output.open('xb') as f:f.write(archive_bytes({NAME+'/'+k:v for k,v in files.items()}))
    output.with_suffix(output.suffix+'.sha256').write_text(hashlib.sha256(output.read_bytes()).hexdigest()+'  '+output.name+'\n',encoding='ascii')
    print(json.dumps({'output':str(output),'files':len(files)}))


if __name__=='__main__':build()
