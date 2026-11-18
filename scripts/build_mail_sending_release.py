"""Freeze the complete SMTP module over the immutable company-research release."""
import ast
import hashlib
import io
import json
from pathlib import Path
import tarfile
from scripts.build_unified_mail_package import archive_bytes
from scripts.build_mail_html_browserless_release import archive_files,apply_script

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-mail-sending-20261030-r1'
VERSION='20261030-smtp-r1'
def normalize(data):return data.replace(b'\r\r\n',b'\n').replace(b'\r\n',b'\n')
def digest(data):return hashlib.sha256(normalize(data)).hexdigest()
def checked_archive(name):
    path=ROOT/'dist'/name
    if hashlib.sha256(path.read_bytes()).hexdigest()!=Path(str(path)+'.sha256').read_text().split()[0]:raise ValueError('Frozen baseline mismatch: '+name)
    return archive_files(path)

def admin_sql(database,versions):
    parts=['\\set ON_ERROR_STOP on','BEGIN;','SET LOCAL search_path=public;',
        'DO $check$ BEGIN IF current_database()<>'+repr(database)+" THEN RAISE EXCEPTION 'Wrong migration database'; END IF; END $check$;"]
    for version,table,data in versions:
        checksum=digest(data)
        ddl='\n'.join('EXECUTE $ddl$'+statement.strip()+';$ddl$;' for statement in data.decode().split(';') if statement.strip())
        parts.append("""DO $migration$
DECLARE previous TEXT;
BEGIN
 IF to_regclass('mail_pilot_actions') IS NULL OR to_regclass('utide_mail_schema_versions') IS NULL THEN
   RAISE EXCEPTION 'Existing mailbox schema is required';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('utide:mail-schema'));
 SELECT checksum INTO previous FROM utide_mail_schema_versions WHERE version='VERSION';
 IF FOUND THEN
   IF previous<>'CHECKSUM' THEN RAISE EXCEPTION 'Migration checksum mismatch'; END IF;
 ELSE
   IF to_regclass('TABLE') IS NOT NULL THEN RAISE EXCEPTION 'Unregistered table exists'; END IF;
   DDL
   INSERT INTO utide_mail_schema_versions(version,checksum) VALUES('VERSION','CHECKSUM');
 END IF;
END $migration$;""".replace('VERSION',version).replace('CHECKSUM',checksum).replace('TABLE',table).replace('DDL',ddl))
        parts.append('REVOKE ALL ON '+table+' FROM PUBLIC;')
        parts.append('GRANT SELECT,INSERT,UPDATE ON '+table+' TO :"app_role";')
    return ('\n'.join(parts)+'\nCOMMIT;\n').encode()

def payload():
    company=checked_archive('utide-company-research-20261027-r1.tar.gz')
    v4=checked_archive('utide-mail-release-20261026-v5-r4.tar.gz')
    compact=checked_archive('utide-wecom-v5-compact-rules-20261024-r1.tar.gz')
    display=checked_archive('utide-wecom-task-display-20261027-r1.tar.gz')
    known=[v4,company];files={};manifest={}
    changed=['app/api.py','app/mail/auto_save.py','app/mail/sending.py','app/mail/sending_batch.py',
        'app/mail/send_batch_store.py','scripts/migrate_mail_sending.py','sql/025_mail_send_actions.sql','sql/026_mail_send_batches.sql']
    guards=['app/mail/pilot.py','app/mail/store.py','app/mail/accounts.py','app/mail/draft_recovery.py',
        'app/mail/draft_html.py','app/mail/draft_merge.py']
    for name in changed+guards:
        sources=[archive[name] for archive in known if name in archive]
        if name in guards:
            if not sources:raise ValueError('Guard baseline missing: '+name)
            data=normalize(sources[-1])
        else:data=normalize((ROOT/name).read_bytes())
        accepted=sorted({digest(value) for value in sources})
        if name=='app/api.py':accepted=[digest(company[name])]
        files[name]=data
        manifest[name]={'before':accepted[0] if sources else None,'after':digest(data),'accepted':accepted}
    files['backend-manifest.json']=json.dumps(manifest,indent=2).encode()
    files['apply_backend.py']=apply_script()
    files['Dockerfile.backend']=b'ARG BASE_IMAGE\nFROM ${BASE_IMAGE}\nCOPY . /opt/utide-mail-sending/\nRUN python /opt/utide-mail-sending/apply_backend.py --root /app --image-build\n'
    runtime=['test_company_research','test_company_research_migration','test_company_research_api','test_company_research_prune',
        'test_mail_research','test_mail_pilot','test_mail_pilot_api','test_mail_batch','test_mail_batch_api','test_mail_batch_store',
        'test_mail_batch_draft_link','test_mail_batch_postgres','test_draft_html','test_draft_recovery','test_mail_draft_merge',
        'test_mail_generation_usage','test_mail_auto_save','test_mail_token_receipt','test_mail_standalone','test_mail_terminal_binding',
        'test_mail_future_sync','test_mail_idle','test_mail_sending','test_mail_sending_batch','test_mail_send_api',
        'test_mail_send_migration','test_mail_send_postgres']
    # Preserve inherited runtime fixtures and scripts; refresh selected source tests and closure.
    for name,data in company.items():
        if name.startswith(('tests/','scripts/','sql/')) and name not in files:files[name]=normalize(data)
    queue=[]
    for module in runtime:
        name='tests/'+module+'.py';files[name]=normalize((ROOT/name).read_bytes());queue.append(name)
    visited=set()
    while queue:
        name=queue.pop()
        if name in visited:continue
        visited.add(name)
        for node in ast.walk(ast.parse(files[name].decode('utf-8-sig'))):
            if isinstance(node,ast.ImportFrom):
                modules=[node.module or '']
                if node.module in ('tests','scripts'):modules=[node.module+'.'+value.name for value in node.names]
            elif isinstance(node,ast.Import):modules=[value.name for value in node.names]
            else:continue
            for module in modules:
                target=module.replace('.','/')+'.py'
                if module.startswith(('tests.','scripts.')) and (ROOT/target).is_file() and target not in visited:
                    files[target]=normalize((ROOT/target).read_bytes());queue.append(target)
    for name in ['configure_mail_sending','mail_operations','install_mail_sending_channel','install_mail_sending_workspace',
        'install_sales_update_skills','patch_wecom_ui','backup_mail_sending_client','restore_mail_sending_stack']:
        source='scripts/'+name+'.py';files[source]=normalize((ROOT/source).read_bytes())
    files['tests/__init__.py']=b'';files['scripts/__init__.py']=b''
    runner="""import argparse,os,sys,unittest
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--postgres',action='store_true');a=p.parse_args()
os.environ['UTIDE_ALLOW_DB_TESTS']='1' if a.postgres else '0'
os.environ['UTIDE_MAIL_SEND_ENABLED']='0'
root=Path(__file__).resolve().parent
sys.path[:0]=[str(root),str(root/'tests'),'/app']
modules=['tests.test_mail_send_postgres'] if a.postgres else MODULES
result=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromNames(modules))
raise SystemExit(0 if result.wasSuccessful() else 1)
""".replace('MODULES',repr(['tests.'+name for name in runtime]))
    files['run_tests.py']=runner.encode()
    channel={};targets={'dist/src/utide-entry.mjs':'modules/wecom_entry/runtime/entry.mjs',
        'dist/src/save-grant.mjs':'modules/wecom_entry/runtime/save-grant.mjs',
        'dist/src/save-intent.mjs':'modules/wecom_entry/runtime/save-intent.mjs'}
    for target,source in targets.items():
        data=normalize((ROOT/source).read_bytes());files['channel-payload/'+target]=data
        before={digest(archive[name]) for archive in (company,display,v4) for name in (source,'channel/'+source,'payload/'+target,'channel/payload/'+target) if name in archive}
        if not before:raise ValueError('Channel baseline missing: '+target)
        channel[target]={'after':digest(data),'accepted':sorted(before)}
    files['channel-manifest.json']=json.dumps(channel,indent=2).encode()
    for path in (ROOT/'modules/wecom_entry').rglob('*.mjs'):
        if any(part in ('node_modules','.private','__pycache__') for part in path.parts):continue
        name=path.relative_to(ROOT).as_posix();files[name]=normalize(path.read_bytes())
    for name in ('test_mail_send_intent','test_mail_batch_send_intent','test_mail_turn_guard'):
        source='tests/'+name+'.mjs';files[source]=normalize((ROOT/source).read_bytes())
    for name in ('save-grant.mjs','turn-guard.mjs','bridge-routing.mjs'):
        source='utide-crm-tools/'+name;files[source]=normalize((ROOT/source).read_bytes())
    skills={}
    for skill in ('utide-first-contact-email','utide-inquiry-reply'):
        name='skills/'+skill+'/SKILL.md';source='openclaw-handoff/workspace/wecom-crm/'+name
        data=normalize((ROOT/source).read_bytes());files[source]=data
        accepted={digest(archive[source]) for archive in (company,v4) if source in archive}
        skills[name]={'after':digest(data),'accepted':sorted(accepted),'allow_create':False}
    files['skills-manifest.json']=json.dumps(skills,indent=2).encode()
    source='modules/wecom_entry/runtime/AGENTS.fragment.md';data=normalize((ROOT/source).read_bytes())
    files['AGENTS.fragment.md']=data
    accepted={hashlib.sha256(normalize(archive[source]).strip()).hexdigest() for archive in (compact,v4) if source in archive}
    files['rules-manifest.json']=json.dumps({'after':hashlib.sha256(data.strip()).hexdigest(),'accepted':sorted(accepted)},indent=2).encode()
    versions=[('025_mail_send_actions','mail_send_actions',files['sql/025_mail_send_actions.sql']),
        ('026_mail_send_batches','mail_send_batches',files['sql/026_mail_send_batches.sql'])]
    for environment,database in (('test','utide_test'),('production','utide_crm')):files['sql/admin-'+environment+'.sql']=admin_sql(database,versions)
    plugin=ROOT/'utide-crm-tools';meta=json.loads((plugin/'package.json').read_text())
    if meta['version']!='0.1.10' or b'x-utide-batch-send-grant' not in (plugin/'dist/index.js').read_bytes():raise ValueError('Compile the current plugin first')
    members={'package/'+name:(plugin/name).read_bytes() for name in ('package.json','openclaw.plugin.json')}
    for name in meta['files']:
        path=plugin/name
        for item in (path.rglob('*') if path.is_dir() else [path]):
            if item.is_file():members['package/'+item.relative_to(plugin).as_posix()]=item.read_bytes()
    files['utide-crm-tools-0.1.10.tgz']=archive_bytes(members)
    files['README.md']=(ROOT/'docs/mail-sending-deployment-20261030.md').read_bytes()
    files['DESIGN.md']=(ROOT/'docs/superpowers/plans/2026-10-30-mail-sending.md').read_bytes()
    files['RELEASE.json']=json.dumps({'release':NAME,'image_version':VERSION,'plugin_version':'0.1.10',
        'base':'20261027-company-research-r1','send_enabled_by_default':False,'server_deployed':False,
        'scope':['single SMTP','batch queue','three sample review','version-bound human approval','shared deduplication','guarded deployment and rollback'],
        'local_verification':{'python_runtime':{'run':241,'skipped':2,'failures':0},'deployment_package_tests':5,'channel_node_tests':32,'plugin_tests':36,'typescript_compiled':True},
        'unverified':['real PostgreSQL lock competition','real SMTP/IMAP/delivery']},indent=2).encode()
    files['SHA256SUMS']=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n' for name,data in sorted(files.items())).encode()
    return files

if __name__=='__main__':
    files=payload();target=ROOT/'dist'/(NAME+'.tar.gz')
    with target.open('xb') as stream:stream.write(archive_bytes({NAME+'/'+name:data for name,data in files.items()}))
    Path(str(target)+'.sha256').write_text(hashlib.sha256(target.read_bytes()).hexdigest()+'  '+target.name+'\n',encoding='ascii')
    print(target)
