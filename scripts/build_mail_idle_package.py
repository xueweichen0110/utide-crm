"""Mail watcher overlay only. Never repack an existing version or include secrets."""
import hashlib
import io
from pathlib import Path
import tarfile

ROOT = Path(__file__).resolve().parents[1]
RELEASE = 'utide-mail-idle-20261020-v1'


def main():
    names = ['app/mail/idle.py', 'scripts/run_mail_idle.py', 'tests/test_mail_idle.py',
             'compose.mail-test.yml', 'deploy/mail-idle/Dockerfile',
             'deploy/mail-idle/requirements.txt', 'scripts/build_mail_idle_package.py',
             'deploy/mail-idle/wheels/imapclient-3.1.0-py2.py3-none-any.whl']
    files = {'backend/' + name: (ROOT / name).read_bytes() for name in names}
    for name in ['mail-idle-deploy.md', 'crm-inbound-sync-handoff.md', 'mail-server-test-guide.md']:
        files['docs/' + name] = (ROOT / 'docs' / name).read_bytes()
    files['README.md'] = (ROOT / 'docs/mail-idle-deploy.md').read_text(encoding='utf-8').replace(
        '](crm-inbound-sync-handoff.md)', '](docs/crm-inbound-sync-handoff.md)').encode()
    files['SHA256SUMS'] = ''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n'
                                 for name, data in sorted(files.items())).encode()
    output = ROOT / 'dist' / (RELEASE + '.tar.gz')
    output.parent.mkdir(exist_ok=True)
    with output.open('xb') as stream, tarfile.open(fileobj=stream, mode='w:gz') as archive:
        for name, data in sorted(files.items()):
            member = tarfile.TarInfo(RELEASE + '/' + name)
            member.size, member.mode, member.mtime = len(data), 0o644, 1792454400
            archive.addfile(member, io.BytesIO(data))
    checksum = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_name(output.name + '.sha256').write_text(f'{checksum}  {output.name}\n', encoding='ascii')
    print(f'{output.name}: {len(files)} files; SHA256 {checksum}')


if __name__ == '__main__':
    main()
