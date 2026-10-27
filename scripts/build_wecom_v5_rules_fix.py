"""Package the reviewed server AGENTS scope compatibility, without live config."""
import hashlib
import json
from pathlib import Path
import tarfile
from scripts.build_wecom_v5_compat_fix import INSTALL
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-wecom-v5-rules-20261024-r1'
TARGET='modules/wecom_entry/tools/install_rules.py'

def main():
    with tarfile.open(ROOT/'dist/utide-mail-release-20261024-v5-r1.tar.gz') as archive:
        before=archive.extractfile('utide-mail-release-20261024-v5-r1/'+TARGET).read()
    after=(ROOT/TARGET).read_bytes()
    files={
        'install_rules.py':after,
        'install.py':INSTALL.replace("base/'patch_channel.py'","base/'install_rules.py'").replace("backup/'patch_channel.py'","backup/'install_rules.py'").encode(),
        'manifest.json':json.dumps({'target':TARGET,'before':hashlib.sha256(before).hexdigest(),
            'after':hashlib.sha256(after).hexdigest()},indent=2).encode(),
        'README.md':b'# Reviewed server rules compatibility\nOnly updates the extracted release installer. No workspace or service changes.\nRun the updated rules and skills previews afterward.\n',
    }
    files['SHA256SUMS']=''.join(hashlib.sha256(v).hexdigest()+'  '+k+'\n' for k,v in sorted(files.items())).encode()
    output=ROOT/'dist'/(NAME+'.tar.gz')
    with output.open('xb') as f:
        f.write(archive_bytes({NAME+'/'+k:v for k,v in files.items()}))
    output.with_suffix(output.suffix+'.sha256').write_text(hashlib.sha256(output.read_bytes()).hexdigest()+'  '+output.name+'\n',encoding='utf-8')
    print(output)

if __name__=='__main__':main()
