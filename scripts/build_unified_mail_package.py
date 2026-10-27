"""One self-contained mail candidate source archive. Explicit allowlist; no server secrets."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile

ROOT=Path(__file__).resolve().parents[1]
RELEASE='utide-mail-leads-batch-20261020-v1'
VERSION='0.1.3'


def archive_bytes(files):
    result=io.BytesIO()
    with gzip.GzipFile(fileobj=result,mode='wb',mtime=0) as compressed:
        with tarfile.open(fileobj=compressed,mode='w') as archive:
            for name,data in sorted(files.items()):
                entry=tarfile.TarInfo(name)
                entry.size=len(data); entry.mode=0o644; entry.mtime=1792454400
                archive.addfile(entry,io.BytesIO(data))
    return result.getvalue()


def payload():
    names={
        '.dockerignore','.env.example','.env.mail-test.example','.env.mail-production.example',
        'Dockerfile','dev/Dockerfile','requirements.txt','requirements-dev.txt',
        'package.json','package-lock.json','.node-version','.python-version',
        'compose.mail-test.yml','compose.mail-production.yml','compose.dev.yml','compose.dev.ecr.yml',
        'wecom-bot.mjs','signed-transport.mjs','notification-delivery.mjs',
        'scripts/bind_mail_account.py','scripts/docker_healthcheck.py','scripts/manage_resource_access.py',
        'scripts/migrate_sales_leads.py','scripts/migrate_mail_batches.py','scripts/patch_wecom_ui.py',
        'scripts/patch_wecom_mail_batch.py','scripts/run_mail_idle.py','scripts/run_mail_pilot.py',
        'scripts/run_mail_setup.py','scripts/run_user_mail.py','scripts/create_wecom_mail_drafts.py',
        'scripts/monitor_wecom_email_replies.py','scripts/notification_recipients.py',
        'scripts/run_daily_intelligence.py','scripts/build_unified_mail_package.py',
        'scripts/test_mail_accounts.py','scripts/test_mail_setup.py',
        'tests/test_bridge_transport.py','tests/test_resource_permissions.py','tests/test_unified_mail_release.py',
        'sql/015_resource_permissions_schema_only.sql','sql/016_mail_pilot.sql',
        'sql/017_mail_production_preflight_readonly.sql','sql/018_sales_leads.sql','sql/019_mail_batches.sql',
        'docs/sales-leads-test-guide.md','docs/development.md','docs/server-deployment.md',
        'ACCESS_CONTROL.md',
    }
    for pattern in ('app/**/*.py','dev/*.sql','tests/test_mail*.py','tests/test_sales_lead*.py',
                    'tests/test_wecom_ui*','tests/test_wecom_mail_batch*','docs/mail*.md',
                    'docs/wecom-ui-hotfix.md','docs/crm-inbound-sync-handoff.md',
                    'openclaw-handoff/channel-ui/*.mjs','materials/mail-batch/*.xlsx','materials/mail-batch/README.md',
                    'openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/**/*.md',
                    'deploy/mail-idle/Dockerfile','deploy/mail-idle/requirements.txt','deploy/mail-idle/wheels/*.whl'):
        names.update(p.relative_to(ROOT).as_posix() for p in ROOT.glob(pattern) if p.is_file())
    plugin_names=['package.json','package-lock.json','openclaw.plugin.json','tsconfig.json','vitest.config.ts',
                  'README.md','DEPLOYMENT-NOTES.zh-CN.md','src/index.ts','src/index.test.ts',
                  'dist/index.js','dist/index.d.ts','dist/index.test.js']
    names.update('utide-crm-tools/'+p for p in plugin_names)
    files={name:(ROOT/name).read_bytes() for name in sorted(names)}
    for name,data in files.items():
        parts=Path(name).parts
        if any(p in ('.private','.git','node_modules','__pycache__') for p in parts):
            raise ValueError('Forbidden package path: '+name)
        if Path(name).name.startswith('.env') and not name.endswith('.example'):
            raise ValueError('Not an environment example: '+name)
        if name.endswith(('.py','.mjs','.ts','.json','.md','.yml','.example')):
            if re.search(rb'-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----|sk-[A-Za-z0-9_-]{32,}',data):
                raise ValueError('Possible secret literal; inspect: '+name)
    package=json.loads(files['utide-crm-tools/package.json'])
    manifest=json.loads(files['utide-crm-tools/openclaw.plugin.json'])
    lock=json.loads(files['utide-crm-tools/package-lock.json'])
    if any(v!=VERSION for v in (package['version'],manifest['version'],lock['version'],lock['packages']['']['version'])):
        raise ValueError('Plugin versions do not match release')
    compiled=files['utide-crm-tools/dist/index.js']
    if any(s.encode() not in compiled for s in ('mail_batch_action','business_lead','mb.')):
        raise ValueError('Plugin dist is stale; rebuild first')
    install_names=['package.json','openclaw.plugin.json','README.md','DEPLOYMENT-NOTES.zh-CN.md','dist/index.js','dist/index.d.ts']
    files[f'plugin/openclaw-plugin-utide-crm-tools-{VERSION}.tgz']=archive_bytes({
        'package/'+name:files['utide-crm-tools/'+name] for name in install_names})
    files['README.md']=files['docs/mail-unified-release.md']
    files['RELEASE.json']=(json.dumps(dict(release=RELEASE,plugin_version=VERSION,skill_version='1.4',
        candidate_image='utide-mail-leads-batch:20261020-v1',production_ready=False,
        migrations='018/019 are test-only; production migration and replica rehearsal required',
        validation='Local mock/API/UI/plugin tests only; real PG tests require server opt-in; no real mailbox acceptance',
        packaging='Self-contained source, not an offline Docker image; dependency downloads needed'),ensure_ascii=False,indent=2)+'\n').encode()
    files['SHA256SUMS']=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in sorted(files.items())).encode()
    return files


def build():
    files=payload()
    output=ROOT/'dist'/(RELEASE+'.tar.gz')
    output.parent.mkdir(exist_ok=True)
    data=archive_bytes({RELEASE+'/'+name:content for name,content in files.items()})
    # Never overwrite a previously issued package; a new artifact requires a new release name.
    with output.open('xb') as stream: stream.write(data)
    digest=hashlib.sha256(data).hexdigest()
    with output.with_name(output.name+'.sha256').open('x',encoding='ascii') as stream:
        stream.write(f'{digest}  {output.name}\n')
    print(json.dumps(dict(path=str(output),files=len(files),bytes=len(data),sha256=digest),ensure_ascii=False))
    return output


if __name__=='__main__': build()
