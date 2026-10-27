"""Package two guarded channel helper updates; never replace the channel monitor."""
import hashlib
import json
from pathlib import Path
import tarfile
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-wecom-task-display-20261027-r1'
SOURCE={'dist/src/utide-entry.mjs':'modules/wecom_entry/runtime/entry.mjs',
        'dist/src/utide-wecom-ui.mjs':'openclaw-handoff/channel-ui/utide-wecom-ui.mjs'}
BASELINES={'dist/src/utide-entry.mjs':{'83865a70beb6ac1abde04e1053d6fe92660d7e5b1432b795e1bd6e73aebd2677'},
           'dist/src/utide-wecom-ui.mjs':{'ddc9bf9858b2cc223065362eed74ac59d43abb3cbfd921874bb3a41ed3915a93'}}

def payload():
    known={name:set(values) for name,values in BASELINES.items()}
    for archive in ['utide-mail-acceptance-fix-20261024-v1.tar.gz','utide-mail-acceptance-fix-20261024-v3-r1.tar.gz',
                    'utide-mail-release-20261026-v5-r4.tar.gz','utide-wecom-task-display-20261027-r1.tar.gz']:
        path=ROOT/'dist'/archive
        if not path.is_file():continue
        with tarfile.open(path) as tar:
            for member in tar.getmembers():
                if not member.isfile():continue
                relative=member.name.split('/',1)[-1]
                for target,source in SOURCE.items():
                    if relative not in (source,'payload/'+target):continue
                    data=tar.extractfile(member).read()
                    if target.endswith('utide-entry.mjs') and b'noteUserMessage' not in data:continue
                    known[target].add(hashlib.sha256(data).hexdigest())
                    known[target].add(hashlib.sha256(data.replace(b'\r\n',b'\n')).hexdigest())
    files={};manifest={}
    for name,source in SOURCE.items():
        data=(ROOT/source).read_bytes().replace(b'\r\n',b'\n')
        files['payload/'+name]=data
        manifest[name]={'after':hashlib.sha256(data).hexdigest(),'accepted_before':sorted(known[name])}
    files['manifest.json']=json.dumps(manifest,indent=2).encode()
    files['install.py']=(ROOT/'scripts/install_wecom_task_display_fix.py').read_bytes()
    files['README.md']=(ROOT/'docs/wecom-task-display-fix-20261027.md').read_bytes()
    for name in ['modules/wecom_entry/runtime/entry.mjs','modules/wecom_entry/runtime/save-intent.mjs',
        'modules/wecom_entry/runtime/save-grant.mjs','modules/wecom_entry/tests/test_entry.mjs',
        'openclaw-handoff/channel-ui/utide-wecom-ui.mjs','tests/test_wecom_paragraphs.mjs',
        'tests/test_wecom_ui.mjs','tests/test_wecom_live_progress.mjs']:
        files[name]=(ROOT/name).read_bytes().replace(b'\r\n',b'\n')
    files['SHA256SUMS']=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in sorted(files.items())).encode()
    return files

if __name__=='__main__':
    files=payload();target=ROOT/'dist'/(NAME+'.tar.gz')
    with target.open('xb') as stream:stream.write(archive_bytes({NAME+'/'+name:data for name,data in files.items()}))
    Path(str(target)+'.sha256').write_text(hashlib.sha256(target.read_bytes()).hexdigest()+'  '+target.name+'\n',encoding='ascii')
    print(target)
