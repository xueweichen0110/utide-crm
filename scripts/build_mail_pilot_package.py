"""Build one mail-only overlay and one versioned plugin, never server secrets."""
from pathlib import Path
import hashlib
import io
import json
import tarfile

ROOT = Path(__file__).resolve().parents[1]
RELEASE = 'utide-mail-pilot-20261017-r1'


def archive_bytes(files):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode='w:gz') as archive:
        for name, data in sorted(files.items()):
            member = tarfile.TarInfo(name)
            member.size, member.mode, member.mtime = len(data), 0o644, 1792195200
            archive.addfile(member, io.BytesIO(data))
    return stream.getvalue()


def build():
    backend = [
        '.dockerignore', '.env.mail-test.example', 'compose.mail-test.yml',
        'app/access_control.py', 'app/api.py', 'app/agent/service.py',
        'scripts/run_mail_pilot.py', 'scripts/run_mail_setup.py', 'scripts/run_user_mail.py',
        'scripts/create_wecom_mail_drafts.py', 'scripts/test_mail_setup.py',
        'scripts/test_mail_accounts.py', 'scripts/check_dev.py',
        'scripts/build_mail_pilot_package.py',
        'tests/test_bridge_transport.py', 'tests/test_resource_permissions.py',
        'tests/test_mail_pilot.py', 'tests/test_mail_pilot_api.py', 'tests/test_mail_pilot_postgres.py',
        'sql/015_resource_permissions_schema_only.sql', 'sql/016_mail_pilot.sql',
        'dev/customer_email_interactions.sql', 'dev/Dockerfile',
    ]
    backend += [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / 'app/mail').glob('*.py'))]
    files = {'backend/' + name: (ROOT / name).read_bytes() for name in backend}
    plugin = ROOT / 'utide-crm-tools'
    version = json.loads((plugin / 'package.json').read_text(encoding='utf-8'))['version']
    assert version == '0.1.1'
    manifest = json.loads((plugin / 'openclaw.plugin.json').read_text(encoding='utf-8'))
    assert manifest['version'] == version
    compiled = (plugin / 'dist/index.js').read_text(encoding='utf-8')
    assert 'identityChecks' in compiled and '配置我的邮箱' in compiled
    plugin_names = ['package.json', 'openclaw.plugin.json', 'README.md', 'DEPLOYMENT-NOTES.zh-CN.md',
                    'dist/index.js', 'dist/index.d.ts']
    files[f'plugin/openclaw-plugin-utide-crm-tools-{version}.tgz'] = archive_bytes({
        'package/' + name: (plugin / name).read_bytes() for name in plugin_names})
    # Source and lockfile accompany the API overlay for reproducible plugin builds.
    for name in ['package.json', 'package-lock.json', 'openclaw.plugin.json', 'tsconfig.json',
                 'vitest.config.ts', 'src/index.ts', 'src/index.test.ts', 'dist/index.js',
                 'dist/index.d.ts', 'README.md', 'DEPLOYMENT-NOTES.zh-CN.md']:
        files['backend/utide-crm-tools/' + name] = (plugin / name).read_bytes()
    for name in ['mail-release-install.md', 'mail-release-review.md', 'mail-current-flow.md',
                 'mail-server-test-guide.md', 'mail-pilot.md', 'development.md']:
        files['docs/' + name] = (ROOT / 'docs' / name).read_bytes()
    files['README.md'] = (ROOT / 'docs/mail-release-install.md').read_bytes()
    files['SHA256SUMS'] = ''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n'
                                 for name, data in sorted(files.items())).encode()
    output = ROOT / 'dist' / (RELEASE + '.tar.gz')
    output.parent.mkdir(exist_ok=True)
    output.write_bytes(archive_bytes({RELEASE + '/' + name: data for name, data in files.items()}))
    checksum = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_name(output.name + '.sha256').write_text(f'{checksum}  {output.name}\n', encoding='ascii')
    print(f'{output.name}: {len(files)} files; SHA256 {checksum}')
    return output


if __name__ == '__main__':
    build()
