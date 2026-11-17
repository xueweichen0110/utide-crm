"""Only change the verified test API image override; never touch production."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import subprocess

BASE='sha256:953cffdd198d56d51e2db420a2fe211c158780c7ac06760bea0036251288b70f'
TARGET='utide-mail-api:20261106-guard-r1-test'
DIRECTORY=Path('/root/utide-intel/.private/mail-tools-v2-test-r2')

def inspect(kind,name):return json.loads(subprocess.check_output(['docker',kind,'inspect',name],text=True))[0]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    live=inspect('container','utide-mail-test-api-1');image=inspect('image',TARGET)
    labels=live['Config'].get('Labels') or {}
    expected=[str(DIRECTORY/'compose.managed.json'),str(DIRECTORY/'compose.v5-r1.images.json')]
    if live['Image']!=BASE:raise ValueError('Test container baseline changed; stop and compare again')
    if labels.get('com.docker.compose.project')!='utide-mail-test':raise ValueError('Project mismatch')
    if labels.get('com.docker.compose.project.config_files','').split(',')!=expected:raise ValueError('Compose files changed')
    manifest=json.loads((Path(__file__).parent/'MANIFEST.json').read_text())
    image_files=json.loads(subprocess.check_output(['docker','run','--rm','--network','none','--entrypoint','python',image['Id'],'-c',
        'import hashlib,json,pathlib; print(json.dumps({n:hashlib.sha256(pathlib.Path("/app",n).read_bytes().replace(b"\\r\\r\\n",b"\\n").replace(b"\\r\\n",b"\\n")).hexdigest() for n in '+repr(list(manifest['files']))+'}))'],text=True))
    if any(image_files.get(n)!=item['after'] for n,item in manifest['files'].items()):raise ValueError('Candidate code mismatch')
    path=DIRECTORY/'compose.v5-r1.images.json';original=path.read_bytes();config=json.loads(original)
    old=config['services']['api']['image']
    if inspect('image',old)['Id']!=BASE:raise ValueError('Configured API baseline mismatch')
    config['services']['api']['image']=TARGET
    if args.apply:
        backup=Path('/root/utide-mail-backups')/('guard-test-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        backup.mkdir(parents=True,exist_ok=False);(backup/path.name).write_bytes(original)
        (backup/'rollback.txt').write_text('Restore compose.v5-r1.images.json from this directory, then run the existing test mail-stack.sh up. No database migration to undo.\n')
        temporary=path.with_name(path.name+'.guard.tmp');temporary.write_text(json.dumps(config,indent=2)+'\n');temporary.replace(path)
        print('Test API override updated; services not restarted. Backup:',backup)
    else:print('Test baseline and candidate verified; preview only.')

if __name__=='__main__':main()
