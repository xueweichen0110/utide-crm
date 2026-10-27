"""Package only management scripts and their guide, never server settings."""
import hashlib
from pathlib import Path
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-mail-operations-20261024-v5-r1'

def main():
    files={name:(ROOT/'scripts'/name).read_bytes() for name in
        ('mail_operations.py','install_mail_operations.py')}
    files['README.md']=(ROOT/'docs/mail-operations-v5.md').read_bytes()
    files['SHA256SUMS']=''.join(hashlib.sha256(v).hexdigest()+'  '+k+'\n'
        for k,v in sorted(files.items())).encode()
    target=ROOT/'dist'/(NAME+'.tar.gz')
    with target.open('xb') as f:f.write(archive_bytes({NAME+'/'+k:v for k,v in files.items()}))
    target.with_suffix(target.suffix+'.sha256').write_text(hashlib.sha256(target.read_bytes()).hexdigest()+'  '+target.name+'\n',encoding='ascii')
    print(target)

if __name__=='__main__':main()
