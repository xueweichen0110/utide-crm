"""Immutable admin-mail v2-r2 package including mailbox-decoupling dependencies."""
import hashlib
from pathlib import Path
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[3]
NAMES=[
    'app/api.py','app/mail/pilot.py','app/mail/store.py',
    'app/mail/batch.py','app/mail/batch_xlsx.py','app/mail/batch_preview.py',
    'tests/test_mail_user_limit.py','tests/test_mail_pilot.py',
    'tests/test_mail_standalone.py','tests/test_mail_pilot_api.py',
    'tests/test_mail_batch.py','tests/test_mail_batch_api.py',
    'tests/test_mail_batch_store.py','tests/test_mail_batch_xlsx.py','tests/test_mail_batch_preview.py',
    'materials/mail-batch/邮件名单模板.xlsx',
    'scripts/bind_mail_account.py',
    'modules/wecom_entry/runtime/AGENTS.fragment.md',
    'modules/wecom_entry/tools/install_rules.py',
    'modules/wecom_entry/MAIL-ADMIN-v2.md',
]

def payload():
    files={name:(ROOT/name).read_bytes() for name in NAMES}
    files['README.md']=files['modules/wecom_entry/MAIL-ADMIN-v2.md']
    files['Dockerfile.api']=('ARG API_IMAGE\nFROM ${API_IMAGE}\n'+''.join(
        f'COPY {name} /app/{name}\n' for name in NAMES
        if name.startswith(('app/','tests/','scripts/','materials/')))).encode()
    files['RELEASE.txt']=b'version=v2\nrevision=admin-mail-users-r2\nbackend_update_required=true\nplugin_update_required=false\n'
    files['SHA256SUMS']=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in sorted(files.items())).encode()
    return files

def main():
    output=ROOT/'dist/wecom-entry-v2-admin-mail-r2/utide-wecom-entry-20261022-v2-admin-mail-r2.tar.gz'
    output.parent.mkdir(parents=True,exist_ok=True)
    data=archive_bytes(payload())
    with output.open('xb') as stream: stream.write(data)
    with output.with_name(output.name+'.sha256').open('x',encoding='ascii') as stream:
        stream.write(f'{hashlib.sha256(data).hexdigest()}  {output.name}\n')
    print(output)

if __name__=='__main__': main()
