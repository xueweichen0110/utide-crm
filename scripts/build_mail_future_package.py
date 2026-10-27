"""Future-only mail scope update. No prose documents or server secrets in the package."""
import hashlib
import json
from pathlib import Path
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]


def payload():
    names=['app/api.py','app/mail/__init__.py','app/mail/accounts.py','app/mail/pilot.py','app/mail/store.py',
           'app/mail/setup.py','app/mail/setup_api.py','app/mail/sync.py','app/mail/sync_control.py','app/mail/idle.py',
           'app/mail/batch.py','app/mail/batch_xlsx.py','app/mail/batch_preview.py','app/mail/batch_store.py','app/mail/batch_generation.py',
           'scripts/bind_mail_account.py','scripts/manage_mail_sync.py','scripts/run_mail_idle.py',
           'scripts/prepare_production_mail_idle.py','scripts/prepare_mail_stack.py','scripts/manage_mail_stack.py','scripts/build_mail_tools_images.py',
           'scripts/patch_wecom_ui.py','sql/022_mail_message_id_scope.sql',
           'modules/wecom_entry/tools/install_rules.py','modules/wecom_entry/tools/install_mail_skills.py',
           'modules/wecom_entry/runtime/AGENTS.fragment.md',
           'openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/SKILL.md',
           'openclaw-handoff/workspace/wecom-crm/skills/utide-inquiry-reply/SKILL.md',
           'tests/test_mail_future_sync.py','tests/test_manage_mail_sync.py','tests/test_mail_pilot.py',
           'tests/test_mail_pilot_api.py','tests/test_mail_standalone.py','tests/test_mail_terminal_binding.py',
           'tests/test_mail_user_limit.py','tests/test_mail_idle.py','tests/test_production_mail_idle.py',
           'tests/test_shared_mail_settings.py','tests/test_prepare_mail_stack.py','tests/test_build_mail_tools_images.py',
           'tests/test_mail_batch.py','tests/test_mail_batch_api.py','tests/test_mail_batch_store.py',
           'tests/test_mail_batch_xlsx.py','tests/test_mail_batch_preview.py',
           'materials/mail-batch/邮件名单模板.xlsx',
           'deploy/mail-idle/requirements.txt','deploy/mail-idle/wheels/imapclient-3.1.0-py2.py3-none-any.whl']
    files={name:(ROOT/name).read_bytes() for name in names}
    mail_hash=hashlib.sha256(''.join(f'{name}:{hashlib.sha256(data).hexdigest()}\n' for name,data in sorted(files.items()) if name.startswith('app/mail/')).encode()).hexdigest()
    files['MAIL_RELEASE.json']=json.dumps({'version':'v2','revision':'mail-tools-dual-environment','mail_code_sha256':mail_hash},indent=2).encode()
    files['.dockerignore']=b'**\n!Dockerfile.api\n!Dockerfile.mail-idle\n!app/\n!app/**\n!scripts/\n!scripts/**\n!tests/\n!tests/**\n!materials/\n!materials/**\n!deploy/\n!deploy/**\n!MAIL_RELEASE.json\n**/__pycache__\n**/.env*\n**/.private\n'
    files['Dockerfile.api']=('ARG API_IMAGE\nFROM ${API_IMAGE}\n'+''.join(
        f'COPY {name} /app/{name}\n' for name in names if name.startswith(('app/','scripts/','tests/','materials/')))+'COPY MAIL_RELEASE.json /app/app/mail/RELEASE.json\n').encode()
    files['Dockerfile.mail-idle']=b'ARG API_IMAGE\nFROM ${API_IMAGE}\nCOPY deploy/mail-idle/requirements.txt /tmp/mail-idle-requirements.txt\nCOPY deploy/mail-idle/wheels/ /tmp/mail-idle-wheels/\nRUN python -m pip install --disable-pip-version-check --no-index --find-links=/tmp/mail-idle-wheels --require-hashes --no-cache-dir -r /tmp/mail-idle-requirements.txt\nCMD ["python", "-m", "scripts.run_mail_idle", "--apply"]\n'
    files['RELEASE.txt']=b'version=v2\nrevision=mail-tools-dual-environment\nenvironments=production,test\nrequires_admin_scope_prepare=true\nplugin_update_required=false\nfirst_contact_skill=1.7\ninquiry_skill=1.2\n'
    files['SHA256SUMS']=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in sorted(files.items())).encode()
    return files


def main():
    output=ROOT/'dist/utide-mail-tools-20261022-v2.tar.gz'
    data=archive_bytes(payload())
    with output.open('xb') as stream: stream.write(data)
    with output.with_name(output.name+'.sha256').open('x',encoding='ascii') as stream:
        stream.write(f'{hashlib.sha256(data).hexdigest()}  {output.name}\n')
    print(output)


if __name__=='__main__': main()
