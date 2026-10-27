"""Freeze a reviewed backend-only increment over acceptance-v1 for both environments."""
import hashlib
import json
from pathlib import Path
import tarfile
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-mail-acceptance-fix-20261024-v2'


def build():
    with tarfile.open(ROOT/'dist/utide-mail-acceptance-fix-20261024-v1.tar.gz') as archive:
        files={'/'.join(m.name.split('/')[1:]):archive.extractfile(m).read() for m in archive.getmembers() if m.isfile()}
    before=files['app/mail/pilot.py']
    for name in ('app/mail/pilot.py','tests/test_mail_pilot.py','scripts/prepare_mail_acceptance_fix.py',
                 'scripts/diagnose_draft_identity.py','tests/test_draft_identity_diagnostics.py',
                 'tests/test_prepare_mail_acceptance_fix.py','docs/draft-content-fix-20261024-v2.md',
                 'docs/draft-identity-investigation-20261024.md','scripts/build_draft_content_fix.py'):
        files[name]=(ROOT/name).read_bytes()
    files['backend-manifest.json']=json.dumps({'app/mail/pilot.py':{
        'before':hashlib.sha256(before).hexdigest(),'after':hashlib.sha256(files['app/mail/pilot.py']).hexdigest()}},indent=2).encode()
    files['runtime-overrides.json']=json.dumps(['RUNTIME_TESTS.json','tests/test_mail_pilot.py',
        'scripts/diagnose_draft_identity.py','tests/test_draft_identity_diagnostics.py']).encode()
    runtime=json.loads(files['RUNTIME_TESTS.json'])
    runtime['modules'].append('tests.test_draft_identity_diagnostics')
    runtime['required_files']+=['scripts/diagnose_draft_identity.py','tests/test_draft_identity_diagnostics.py']
    files['RUNTIME_TESTS.json']=json.dumps(runtime,indent=2).encode()
    files['README.md']=files['docs/draft-content-fix-20261024-v2.md']
    files['RELEASE.json']=json.dumps({'release':NAME,'plugin':'0.1.7 unchanged',
        'base':'20261024-acceptance-v1','status':'server-acceptance-pending',
        'environments':['test','production'],'backend_changed_files':['app/mail/pilot.py']},indent=2).encode()
    files['SHA256SUMS']=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n'
        for name,data in sorted(files.items()) if name!='SHA256SUMS').encode()
    output=ROOT/'dist'/(NAME+'.tar.gz')
    with output.open('xb') as stream:stream.write(archive_bytes({NAME+'/'+name:data for name,data in files.items()}))
    output.with_suffix('.gz.sha256').write_text(hashlib.sha256(output.read_bytes()).hexdigest()+'  '+output.name+'\n',encoding='ascii')
    print(json.dumps({'output':str(output),'files':len(files)}))


if __name__=='__main__':build()
