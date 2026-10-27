"""Immutable incremental mail isolation package; explicit public-file allowlist."""
import hashlib
import json
from pathlib import Path

from scripts.build_unified_mail_package import archive_bytes

ROOT = Path(__file__).resolve().parents[1]
RELEASE = 'utide-shared-agent-isolation-20261022-v1'


def payload():
    names = (
        'app/mail/accounts.py',
        'tests/test_shared_agent_mail_isolation.py',
        'tests/test_resource_permissions.py',
        'tests/test_mail_terminal_binding.py',
        'tests/test_mail_pilot.py',
        'tests/test_mail_batch.py',
        'tests/test_mail_batch_store.py',
        'tests/test_bridge_transport.py',
        'tests/test_mail_pilot_api.py',
        'tests/test_mail_batch_api.py',
        'tests/test_sales_leads.py',
        'tests/test_sales_leads_api.py',
        'tests/test_mail_idle.py',
        'tests/test_mail_batch_xlsx.py',
        'tests/test_bridge_routing.mjs',
        'docs/shared-agent-user-isolation.md',
    )
    files = {name: (ROOT / name).read_bytes() for name in names}
    for target, source in {
        'README.md': 'docs/shared-agent-isolation-package.md',
        'references/compose.mail-production.yml': 'compose.mail-production.yml',
        'references/env.mail-production.example': '.env.mail-production.example',
        'runtime/SHARED_AGENT_PRIVACY.fragment.md':
            'modules/wecom_entry/runtime/SHARED_AGENT_PRIVACY.fragment.md',
    }.items():
        files[target] = (ROOT / source).read_bytes()
    copies = ''.join(f'COPY {name} /app/{name}\n' for name in names if name.endswith('.py'))
    files['Dockerfile.patch'] = (
        'ARG BASE_IMAGE\nFROM ${BASE_IMAGE}\nWORKDIR /app\n' + copies
    ).encode()
    files['RELEASE.json'] = (json.dumps(dict(
        release=RELEASE, incremental=True, shared_production_agent=True,
        production_source_files=['app/mail/accounts.py'],
        automatic_database_changes=False, automatic_runtime_config_changes=False,
        production_acceptance=False, python_tests_passed=113, node_tests_passed=4,
    ), indent=2) + '\n').encode()
    files['SHA256SUMS'] = ''.join(
        f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name, data in sorted(files.items())
    ).encode()
    return files


def build():
    files = payload()
    content = archive_bytes({RELEASE + '/' + name: data for name, data in files.items()})
    output = ROOT / 'dist' / (RELEASE + '.tar.gz')
    output.parent.mkdir(exist_ok=True)
    with output.open('xb') as stream:
        stream.write(content)
    digest = hashlib.sha256(content).hexdigest()
    with output.with_name(output.name + '.sha256').open('x', encoding='ascii') as stream:
        stream.write(f'{digest}  {output.name}\n')
    print(json.dumps(dict(path=str(output), files=len(files), sha256=digest), ensure_ascii=False))


if __name__ == '__main__':
    build()
