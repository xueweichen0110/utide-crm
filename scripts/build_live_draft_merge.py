"""Package one reviewed live-draft workflow for both isolated environments."""
import hashlib
import json
from pathlib import Path
import tarfile
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-mail-acceptance-fix-20261024-v3-r1'
APPLY='''import hashlib,json,shutil
from pathlib import Path
base=Path(__file__).resolve().parent;root=Path('/app');plan={}
for name,m in json.loads((base/'backend-manifest.json').read_text()).items():
 target=root/name;data=(base/name).read_bytes()
 if target.is_symlink() or not target.resolve().is_relative_to(root):raise SystemExit('Unsafe target')
 current=hashlib.sha256(target.read_bytes()).hexdigest() if target.exists() else None
 if current not in m['before']+[m['after']]:raise SystemExit('Unknown baseline: '+name)
 if hashlib.sha256(data).hexdigest()!=m['after']:raise SystemExit('Package mismatch: '+name)
 compile(data,name,'exec');plan[target]=data
for target,data in plan.items():target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
runtime=Path('/opt/utide-v5')
for name in json.loads((base/'runtime-overrides.json').read_text()):
 target=runtime/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(base/name,target)
print('Live draft merge applied; no database, credentials or mailbox changed')
'''


def read_archive(version):
    with tarfile.open(ROOT/'dist'/f'utide-mail-acceptance-fix-20261024-{version}.tar.gz') as t:
        return {'/'.join(m.name.split('/')[1:]):t.extractfile(m).read() for m in t.getmembers() if m.isfile()}


def build():
    v1=read_archive('v1');v2=read_archive('v2');files=dict(v2)
    updates=['app/mail/pilot.py','app/mail/draft_merge.py','app/api.py',
        'tests/test_mail_pilot.py','tests/test_mail_draft_merge.py','tests/test_mail_pilot_api.py',
        'tests/test_prepare_mail_acceptance_fix.py','scripts/prepare_mail_acceptance_fix.py',
        'utide-crm-tools/src/index.ts','utide-crm-tools/src/index.test.ts',
        'utide-crm-tools/dist/index.js','utide-crm-tools/dist/index.d.ts','utide-crm-tools/dist/index.test.js',
        'utide-crm-tools/package.json','utide-crm-tools/package-lock.json','utide-crm-tools/openclaw.plugin.json',
        'utide-crm-tools/turn-guard.mjs','utide-crm-tools/turn-guard.d.mts',
        'modules/wecom_entry/runtime/entry.mjs','modules/wecom_entry/runtime/save-grant.mjs',
        'modules/wecom_entry/tools/patch_channel.py','modules/wecom_entry/tools/install_mail_skills.py',
        'modules/wecom_entry/tests/test_merge_continuation.mjs','scripts/build_live_draft_merge.py',
        'modules/wecom_entry/tests/test_server_compat.py','modules/wecom_entry/tests/test_mail_skills_install.py',
        'docs/live-draft-merge-20261024-v3.md','docs/superpowers/plans/2026-10-24-live-draft-merge.md']
    updates += [f'openclaw-handoff/workspace/wecom-crm/skills/{skill}/SKILL.md' for skill in ('utide-first-contact-email','utide-inquiry-reply')]
    for name in updates:files[name]=(ROOT/name).read_bytes()
    changed=('app/mail/pilot.py','app/mail/draft_merge.py','app/api.py')
    files['backend-manifest.json']=json.dumps({name:{'before':list(dict.fromkeys(
        hashlib.sha256(source[name]).hexdigest() if name in source else None for source in (v1,v2))),
        'after':hashlib.sha256(files[name]).hexdigest()} for name in changed},indent=2).encode()
    files['apply_backend.py']=APPLY.encode()
    runtime=json.loads(files['RUNTIME_TESTS.json']);runtime['modules'].append('tests.test_mail_draft_merge')
    runtime['required_files'].append('tests/test_mail_draft_merge.py')
    files['RUNTIME_TESTS.json']=json.dumps(runtime,indent=2).encode()
    files['runtime-overrides.json']=json.dumps(['RUNTIME_TESTS.json','tests/test_mail_pilot.py',
        'tests/test_mail_pilot_api.py','tests/test_mail_draft_merge.py','tests/test_draft_identity_diagnostics.py',
        'scripts/diagnose_draft_identity.py']).encode()
    for name in list(files):
        if name.startswith('plugin/'):del files[name]
    pluginfiles=['package.json','openclaw.plugin.json','dist/index.js','bridge-routing.mjs','bridge-routing.d.mts',
        'save-grant.mjs','save-grant.d.mts','turn-guard.mjs','turn-guard.d.mts','README.md','DEPLOYMENT-NOTES.zh-CN.md']
    files['plugin/openclaw-plugin-utide-crm-tools-0.1.8.tgz']=archive_bytes({
        'package/'+name:(ROOT/'utide-crm-tools'/name).read_bytes() for name in pluginfiles})
    files['README.md']=files['docs/live-draft-merge-20261024-v3.md']
    files['RELEASE.json']=json.dumps({'release':NAME,'plugin':'0.1.8','base':['acceptance-v1','acceptance-v2'],
        'status':'server-acceptance-pending','environments':['test','production'],'backend_changed_files':list(changed)},indent=2).encode()
    files['SHA256SUMS']=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n' for name,data in sorted(files.items()) if name!='SHA256SUMS').encode()
    output=ROOT/'dist'/(NAME+'.tar.gz')
    with output.open('xb') as stream:stream.write(archive_bytes({NAME+'/'+name:data for name,data in files.items()}))
    output.with_suffix('.gz.sha256').write_text(hashlib.sha256(output.read_bytes()).hexdigest()+'  '+output.name+'\n',encoding='ascii')
    print(json.dumps({'output':str(output),'files':len(files)}))


if __name__=='__main__':build()
