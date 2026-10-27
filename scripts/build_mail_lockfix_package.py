"""Issue a minimal, immutable patch on the existing 20261020 candidate image."""
import hashlib
from pathlib import Path
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
RELEASE='utide-mail-batch-lockfix-20261021-v2'


def build():
    sources=('app/mail/batch.py','app/mail/batch_store.py','tests/test_mail_batch.py','tests/test_mail_batch_store.py')
    files={name:(ROOT/name).read_bytes() for name in sources}
    files['README.md']=(ROOT/'docs/mail-batch-lockfix-20261021-v2.md').read_bytes()
    files['Dockerfile.patch']=('FROM utide-mail-leads-batch:20261020-v1\n'+''.join(f'COPY {name} /app/{name}\n' for name in sources)).encode()
    files['SHA256SUMS']=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in sorted(files.items())).encode()
    output=ROOT/'dist'/(RELEASE+'.tar.gz')
    content=archive_bytes({RELEASE+'/'+name:data for name,data in files.items()})
    with output.open('xb') as stream: stream.write(content)
    digest=hashlib.sha256(content).hexdigest()
    output.with_name(output.name+'.sha256').write_text(f'{digest}  {output.name}\n',encoding='ascii')
    print(f'{output.name}: {len(files)} files; SHA256 {digest}')


if __name__=='__main__': build()
