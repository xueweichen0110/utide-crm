"""Build an immutable, allowlisted channel-entry patch archive; no official code or secrets."""
import hashlib
from pathlib import Path
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[3]
RELEASE='utide-wecom-entry-20261022-v2'
OUTPUT_DIR=ROOT/'dist'/'wecom-entry-v2-mailbox-drafts'

def build():
    names=[
        'modules/wecom_entry/tools/patch_channel.py','modules/wecom_entry/tools/install_rules.py','modules/wecom_entry/tools/install_mail_skills.py',
        'scripts/patch_wecom_ui.py','scripts/patch_wecom_mail_batch.py',
        'modules/wecom_entry/runtime/entry.mjs','modules/wecom_entry/runtime/AGENTS.fragment.md',
        'openclaw-handoff/channel-ui/utide-mail-batch.mjs','openclaw-handoff/channel-ui/utide-wecom-ui.mjs',
        'utide-crm-tools/bridge-routing.mjs',
        'modules/wecom_entry/README.md','modules/wecom_entry/DEPLOYMENT.md','modules/wecom_entry/UPDATE-v2.md','docs/wecom-ui-hotfix.md','docs/mail-batch-deploy.md',
        'modules/wecom_entry/FILE-SUMMARY-v2.md',
        'modules/wecom_entry/MAILBOX-DRAFTS-v2.md',
        'modules/wecom_entry/tests/test_entry.mjs','modules/wecom_entry/tests/fixtures/dispatch.mjs','modules/wecom_entry/tests/test_patch.py',
        'modules/wecom_entry/tests/test_rules.py',
        'modules/wecom_entry/tests/test_mail_skills_install.py',
        'tests/test_wecom_ui.mjs','tests/test_wecom_mail_batch.mjs',
        'app/mail/batch.py','app/mail/batch_xlsx.py','app/mail/batch_preview.py',
        'app/mail/pilot.py','app/mail/store.py',
        'tests/test_mail_batch.py','tests/test_mail_batch_xlsx.py','tests/test_mail_batch_preview.py',
        'tests/test_mail_batch_api.py','tests/test_mail_batch_store.py','tests/test_mail_pilot.py',
        'tests/test_mail_standalone.py',
        'materials/mail-batch/邮件名单模板.xlsx',
        'openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/SKILL.md',
        'openclaw-handoff/workspace/wecom-crm/skills/utide-inquiry-reply/SKILL.md',
    ]
    files={name:(ROOT/name).read_bytes() for name in names}
    files['README.md']=files['modules/wecom_entry/MAILBOX-DRAFTS-v2.md']
    files['Dockerfile.api']=('ARG API_IMAGE\nFROM ${API_IMAGE}\n'+''.join(f'COPY {name} /app/{name}\n' for name in names if name.startswith(('app/','tests/test_mail_','materials/mail-batch/','openclaw-handoff/workspace/')))).encode()
    plugin_files=['package.json','openclaw.plugin.json','dist/index.js','bridge-routing.mjs','bridge-routing.d.mts','README.md','DEPLOYMENT-NOTES.zh-CN.md']
    files['plugin/openclaw-plugin-utide-crm-tools-0.1.5.tgz']=archive_bytes({'package/'+name:(ROOT/'utide-crm-tools'/name).read_bytes() for name in plugin_files})
    files['RELEASE.txt']=b'version=v2\nrevision=mailbox-drafts\nbackend_update_required=true\nbusiness_plugin_version=0.1.5\n'
    files['compose.api-image.override.yml']=b'services:\n  api:\n    image: ${UTIDE_ENTRY_API_IMAGE:?Set the reviewed entry v2 API image}\n'
    files['SHA256SUMS']=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in sorted(files.items())).encode()
    content=archive_bytes({RELEASE+'/'+name:data for name,data in files.items()})
    OUTPUT_DIR.mkdir(parents=True,exist_ok=True)
    output=OUTPUT_DIR/(RELEASE+'.tar.gz')
    with output.open('xb') as stream: stream.write(content)
    with output.with_name(output.name+'.sha256').open('x',encoding='ascii') as stream:
        stream.write(f'{hashlib.sha256(content).hexdigest()}  {output.name}\n')
    print(str(output))

if __name__=='__main__': build()
