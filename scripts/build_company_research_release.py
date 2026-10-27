"""Build a guarded overlay for public company research on existing HTML mail images."""
import ast
import hashlib
import json
from pathlib import Path
from scripts.build_unified_mail_package import archive_bytes
from scripts.build_mail_html_browserless_release import archive_files,apply_script
from scripts.build_wecom_task_display_fix import payload as channel_payload

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-company-research-20261027-r1'

def payload():
    archive_names=[
        'utide-mail-release-20261024-v5-r1.tar.gz','utide-mail-release-20261026-v5-r4.tar.gz',
        'utide-mail-release-20261026-v5-r5.tar.gz','utide-mail-html-draft-20261026-r1.tar.gz',
        'utide-mail-html-draft-20261026-r2.tar.gz','utide-mail-usage-compact-20261026-r1.tar.gz',
        'utide-mail-draft-identity-20261026-r1.tar.gz','utide-mail-acceptance-fix-20261024-v3-r1.tar.gz',
        'utide-mail-html-browserless-20261026-r3.tar.gz']
    archives=[]
    for name in archive_names:
        path=ROOT/'dist'/name
        if hashlib.sha256(path.read_bytes()).hexdigest()!=Path(str(path)+'.sha256').read_text().split()[0]:
            raise ValueError('Frozen baseline checksum mismatch: '+name)
        archives.append(archive_files(path))
    backend=['app/api.py','app/mail/research.py','app/mail/research_store.py','app/company_research.py','app/research_runner.py',
        'scripts/migrate_company_research.py','scripts/migrate_mail_research.py','scripts/prune_company_research.py','scripts/smoke_company_research.py',
        'sql/023_mail_research_jobs.sql','sql/024_company_research_jobs.sql']
    backend += ['app/mail/batch.py','app/mail/batch_store.py','app/mail/store.py',
        'app/mail/pilot.py','app/mail/draft_merge.py','app/mail/draft_html.py','app/mail/draft_recovery.py',
        'app/mail/batch_generation.py','app/agent/exhibitors.py','scripts/summarize_mail_generation_usage.py']
    backend += [str(path.relative_to(ROOT)).replace('\\','/') for path in (ROOT/'modules/iqs_search').glob('*.mjs') if not path.name.endswith('.test.mjs')]
    files={};manifest={}
    for name in backend:
        data=(ROOT/name).read_bytes().replace(b'\r\n',b'\n');files[name]=data
        known={hashlib.sha256(archive[name].replace(b'\r\n',b'\n')).hexdigest() for archive in archives if name in archive}
        for archive in archives:
            entry=json.loads(archive.get('backend-manifest.json',b'{}')).get(name,{})
            for value in [entry.get('before'),entry.get('after'),entry.get('accepted',[])]:
                known.update(candidate for candidate in (value if isinstance(value,list) else [value])
                    if isinstance(candidate,str) and len(candidate)==64)
        required=name in {'app/api.py','app/mail/research.py','modules/iqs_search/runner.mjs'}
        manifest[name]={'before':next(iter(sorted(known)),None) if required else None,
            'after':hashlib.sha256(data).hexdigest(),'accepted':sorted(known)}
    files['backend-manifest.json']=json.dumps(manifest,indent=2).encode();files['apply_backend.py']=apply_script()
    for path in (ROOT/'modules/iqs_search').glob('*.test.mjs'):
        files[str(path.relative_to(ROOT)).replace('\\','/')]=path.read_bytes().replace(b'\r\n',b'\n')
    files['Dockerfile.backend']=b'ARG BASE_IMAGE\nFROM ${BASE_IMAGE}\nCOPY . /opt/utide-company-research/\nRUN python /opt/utide-company-research/apply_backend.py --root /app --image-build\n'
    for name in ['scripts/prepare_mail_acceptance_fix.py','scripts/mail_operations.py','scripts/patch_wecom_ui.py',
        'scripts/install_sales_update_skills.py',
        'scripts/enable_mail_browserless.py','scripts/install_company_research_skill.py',
        'tests/test_company_research.py','tests/test_company_research_migration.py','tests/test_company_research_api.py',
        'tests/test_company_research_prune.py','tests/test_mail_research.py']:
        files[name]=(ROOT/name).read_bytes().replace(b'\r\n',b'\n')
    runtime_tests=['test_company_research','test_company_research_migration','test_company_research_api',
        'test_company_research_prune','test_mail_research','test_mail_pilot','test_mail_pilot_api',
        'test_mail_batch','test_mail_batch_api','test_mail_batch_store','test_mail_batch_draft_link','test_mail_batch_postgres',
        'test_draft_html','test_draft_recovery','test_mail_draft_merge','test_mail_generation_usage',
        'test_mail_auto_save','test_mail_token_receipt','test_mail_standalone','test_mail_terminal_binding',
        'test_mail_future_sync','test_mail_idle']
    for module in runtime_tests:
        name='tests/'+module+'.py';files[name]=(ROOT/name).read_bytes().replace(b'\r\n',b'\n')
    # Ship the actual test helpers too; an image must not borrow them from a checkout.
    queue=['tests/'+module+'.py' for module in runtime_tests];visited=set()
    while queue:
        name=queue.pop()
        if name in visited:continue
        visited.add(name)
        for statement in ast.walk(ast.parse(files[name].decode('utf-8-sig'))):
            if isinstance(statement,ast.ImportFrom):
                modules=[statement.module or '']
                if statement.module in ('tests','scripts'):modules=[statement.module+'.'+value.name for value in statement.names]
            elif isinstance(statement,ast.Import):modules=[value.name for value in statement.names]
            else:continue
            for module in modules:
                target=module.replace('.','/')+'.py'
                if module.startswith(('tests.','scripts.')) and (ROOT/target).is_file() and target not in files:
                    files[target]=(ROOT/target).read_bytes().replace(b'\r\n',b'\n');queue.append(target)
    files['tests/__init__.py']=b'';files['scripts/__init__.py']=b''
    files['run_tests.py']=("import os,sys,unittest\nfrom pathlib import Path\nos.environ['UTIDE_ALLOW_DB_TESTS']='0'\nroot=Path(__file__).resolve().parent\nsys.path[:0]=[str(root),str(root/'tests'),'/app']\nsuite=unittest.defaultTestLoader.loadTestsFromNames("+repr(['tests.'+module for module in runtime_tests])+")\nraise SystemExit(0 if unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful() else 1)\n").encode()
    for name,data in channel_payload().items():files['channel/'+name]=data
    skill=(ROOT/'openclaw-handoff/workspace/wecom-crm/skills/utide-company-research/SKILL.md').read_bytes().replace(b'\r\n',b'\n')
    accepted={'af13fd3791c970a02d2a93990272f5d9fb4143829d66e8951410a74fb56f3d4b','eef6f63b7c3a66db8eba118f64bf04dc752daa22866c98391f3aa8f3f13e2825'}
    source='openclaw-handoff/workspace/wecom-crm/skills/utide-company-research/SKILL.md'
    accepted.update(hashlib.sha256(archive[source].replace(b'\r\n',b'\n')).hexdigest() for archive in archives if source in archive)
    files['company-research-SKILL.md']=skill
    files['company-skill-manifest.json']=json.dumps({'after':hashlib.sha256(skill).hexdigest(),'accepted':sorted(accepted)},indent=2).encode()
    skills={}
    for name in ['skills/utide-company-research/SKILL.md','skills/utide-first-contact-email/SKILL.md',
        'skills/utide-inquiry-reply/SKILL.md','skills/utide-first-contact-email/references/sales-workflow.md']:
        source='openclaw-handoff/workspace/wecom-crm/'+name
        data=(ROOT/source).read_bytes().replace(b'\r\n',b'\n');files[source]=data
        known={hashlib.sha256(archive[source].replace(b'\r\r\n',b'\n').replace(b'\r\n',b'\n')).hexdigest() for archive in archives if source in archive}
        if 'utide-company-research' in name:known.update(accepted)
        skills[name]={'after':hashlib.sha256(data).hexdigest(),'accepted':sorted(known),'allow_create':'/references/' in name}
    files['skills-manifest.json']=json.dumps(skills,indent=2).encode()
    plugin=ROOT/'utide-crm-tools';package=json.loads((plugin/'package.json').read_text())
    package_files={'package/'+name:(plugin/name).read_bytes() for name in ('package.json','openclaw.plugin.json')}
    for directory in package['files']:
        path=plugin/directory
        if path.is_dir():
            for member in path.rglob('*'):
                if member.is_file():package_files['package/'+str(member.relative_to(plugin)).replace('\\','/')]=member.read_bytes()
        elif path.is_file():package_files['package/'+directory]=path.read_bytes()
    files['utide-crm-tools-0.1.9.tgz']=archive_bytes(package_files)
    files['docs/mail-batch-draft-link-20261027.md']=(ROOT/'docs/mail-batch-draft-link-20261027.md').read_bytes()
    files['RELEASE.json']=json.dumps({'release':NAME,'date':'2026-10-27','server_deployed':False,
        'plugin_version':'0.1.9','scope':['public-company-research','batch-draft-edit-link','html-preservation','usage-metrics','compact-skills'],
        'offline_verification':{'python_tests':210,'postgres_skipped':1,'node_tests':69,'plugin_tests':36},
        'unverified':['real PostgreSQL migration/recursive SQL','real mailbox/HTML merge','IQS/Browserless latency'],
        'immutable_baselines':archive_names},indent=2).encode()
    files['README.md']=(ROOT/'docs/company-direct-research-20261027.md').read_bytes()
    files['SHA256SUMS']=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in sorted(files.items())).encode()
    return files

if __name__=='__main__':
    files=payload();target=ROOT/'dist'/(NAME+'.tar.gz')
    with target.open('xb') as stream:stream.write(archive_bytes({NAME+'/'+name:data for name,data in files.items()}))
    Path(str(target)+'.sha256').write_text(hashlib.sha256(target.read_bytes()).hexdigest()+'  '+target.name+'\n',encoding='ascii')
    print(target)
