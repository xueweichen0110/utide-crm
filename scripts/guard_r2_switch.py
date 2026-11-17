"""Preview/apply only the test API override, preserving a hotfix-aware rollback."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import subprocess

DIRECTORY=Path('/root/utide-intel/.private/mail-tools-v2-test-r2')
TARGET='utide-mail-api:20261106-guard-r2-test'
ROLLBACK='utide-mail-api:20261106-runtime-baseline-test'

def inspect(kind,name):return json.loads(subprocess.check_output(['docker',kind,'inspect',name],text=True))[0]

def hashes(prefix,names):
    code='import hashlib,json,pathlib; print(json.dumps({n:hashlib.sha256(pathlib.Path("/app",n).read_bytes().replace(b"\\r\\r\\n",b"\\n").replace(b"\\r\\n",b"\\n")).hexdigest() for n in '+repr(list(names))+'}))'
    return json.loads(subprocess.check_output(prefix+['-c',code],text=True))

def image_hashes(image,names):
    return hashes(['docker','run','--rm','--pull=never','--network','none','--entrypoint','python',image],names)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    package=Path(__file__).resolve().parent;manifest=json.loads((package/'MANIFEST.json').read_text())
    expected=manifest['live_hashes'];candidate=dict(expected)
    candidate.update({n:item['after'] for n,item in manifest['phases']['guard'].items()})
    live=inspect('container','utide-mail-test-api-1');labels=live['Config'].get('Labels') or {}
    files=[str(DIRECTORY/'compose.managed.json'),str(DIRECTORY/'compose.v5-r1.images.json')]
    if live['Image']!=manifest['base_image_id']:raise ValueError('Running test image baseline changed')
    if labels.get('com.docker.compose.project')!='utide-mail-test':raise ValueError('Project mismatch')
    if labels.get('com.docker.compose.project.config_files','').split(',')!=files:raise ValueError('Compose files changed')
    if hashes(['docker','exec','utide-mail-test-api-1','python'],expected)!=expected:raise ValueError('Running source changed; capture a new baseline')
    recovery=inspect('image',ROLLBACK);new=inspect('image',TARGET)
    if image_hashes(recovery['Id'],expected)!=expected:raise ValueError('Rollback does not preserve the current running source')
    if image_hashes(new['Id'],candidate)!=candidate:raise ValueError('Candidate source mismatch')
    path=DIRECTORY/'compose.v5-r1.images.json';original=path.read_bytes();config=json.loads(original)
    if inspect('image',config['services']['api']['image'])['Id']!=manifest['base_image_id']:
        raise ValueError('Configured API image mismatch')
    config['services']['api']['image']=TARGET
    rollback=json.loads(original);rollback['services']['api']['image']=ROLLBACK
    if args.apply:
        backup=Path('/root/utide-mail-backups')/('guard-r2-test-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        backup.mkdir(parents=True,exist_ok=False)
        (backup/'original.images.json').write_bytes(original)
        (backup/'rollback.images.json').write_text(json.dumps(rollback,indent=2)+'\n')
        (backup/'images.json').write_text(json.dumps({'candidate':new['Id'],'rollback':recovery['Id']},indent=2)+'\n')
        temporary=path.with_name(path.name+'.guard.tmp');temporary.write_text(json.dumps(config,indent=2)+'\n');temporary.replace(path)
        print('Test API override updated; services not restarted. Backup:',backup)
    else:print('Current source, candidate and hotfix-aware rollback verified; preview only.')

if __name__=='__main__':main()
