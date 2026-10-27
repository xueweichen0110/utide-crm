"""Build the immutable unified-project listener package, without prose documents."""
import hashlib
from pathlib import Path
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]


def payload():
    names=['app/mail/idle.py','scripts/run_mail_idle.py',
           'scripts/prepare_production_mail_idle.py','tests/test_mail_idle.py',
           'tests/test_production_mail_idle.py','deploy/mail-idle/Dockerfile',
           'deploy/mail-idle/requirements.txt',
           'deploy/mail-idle/wheels/imapclient-3.1.0-py2.py3-none-any.whl']
    files={name:(ROOT/name).read_bytes() for name in names}
    files['Dockerfile.production-idle']=files['deploy/mail-idle/Dockerfile']+b'\nCOPY scripts/prepare_production_mail_idle.py /app/scripts/prepare_production_mail_idle.py\nCOPY tests/test_production_mail_idle.py /app/tests/test_production_mail_idle.py\n'
    files['RELEASE.txt']=b'version=v2\nrevision=production-mail-idle-unified-r2\ncompose_project=utide-mail-production\n'
    files['SHA256SUMS']=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in sorted(files.items())).encode()
    return files


def main():
    output=ROOT/'dist/utide-mail-production-idle-20261022-v2-unified-r2.tar.gz'
    data=archive_bytes(payload())
    with output.open('xb') as stream: stream.write(data)
    with output.with_name(output.name+'.sha256').open('x',encoding='ascii') as stream:
        stream.write(f'{hashlib.sha256(data).hexdigest()}  {output.name}\n')
    print(output)


if __name__=='__main__': main()
