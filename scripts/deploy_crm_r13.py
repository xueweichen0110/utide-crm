"""Server-side r13 candidate deployment. Default: export, verify and preflight only."""
import argparse,hashlib,importlib.util,json,shutil,subprocess,sys,time
from datetime import datetime
from pathlib import Path

GATEWAY='openclaw_20260312'
APIS=['utide-mail-test-api-1','utide-mail-production-api-1']

def run(*args,input=None):
    result=subprocess.run(args,input=input,text=True,capture_output=True)
    if result.returncode:raise RuntimeError('Command failed: '+' '.join(args)+'\n'+result.stderr[-2000:])
    return result.stdout.strip()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-dir',default=str(Path(__file__).resolve().parent))
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args();release=Path(args.release_dir).resolve()
    for line in (release/'SHA256SUMS').read_text().splitlines():
        expected,name=line.split('  ',1);target=(release/name).resolve()
        if not target.is_relative_to(release) or hashlib.sha256(target.read_bytes()).hexdigest()!=expected:
            raise ValueError('Release checksum mismatch: '+name)
    spec=importlib.util.spec_from_file_location('prepare_r12_2',release/'prepare.py')
    prepare=importlib.util.module_from_spec(spec);spec.loader.exec_module(prepare)
    manifest=json.loads((release/'MANIFEST.json').read_text())
    paths=run('docker','exec',GATEWAY,'find','/root/.openclaw/npm','-path','*/@wecom/wecom-openclaw-plugin/package.json','-type','f').splitlines()
    if len(paths)!=1:raise ValueError('Expected exactly one installed WeCom channel')
    channel=paths[0].removesuffix('/package.json')
    tools='/root/.openclaw/extensions/utide-crm-tools'
    stamp=datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    backup=Path('/root/utide-backups/crm-r12')/('r13-'+stamp)
    backup.mkdir(parents=True,exist_ok=False,mode=0o700)
    surfaces=[(api,'/app','backend',api) for api in APIS]+[(GATEWAY,channel,'channel','channel'),(GATEWAY,tools,'tools','tools')]
    records=[]
    print('Backup and staging:',backup,flush=True)
    for container,remote,group,label in surfaces:
        before=backup/label/'before';after=backup/label/'after'
        for name in manifest[group]:
            dest=before/name;dest.parent.mkdir(parents=True,exist_ok=True)
            state=run('docker','exec',container,'sh','-c','if [ -f "$1" ]; then printf EXISTS; elif [ -e "$1" ]; then printf INVALID; else printf ABSENT; fi','sh',remote+'/'+name)
            if state=='EXISTS':run('docker','cp',container+':'+remote+'/'+name,str(dest))
            elif state!='ABSENT' or not manifest[group][name].get('allow_create'):raise ValueError('Missing or invalid prerequisite: '+name)
        shutil.copytree(before,after)
        changes=prepare.plan(after,group)
        for name,data in changes.items():
            (after/name).parent.mkdir(parents=True,exist_ok=True)
            (after/name).write_bytes(data)
            if name.endswith(('.mjs','.js')):
                run('docker','exec','-i',GATEWAY,'node','--input-type=module','--check',input=data.decode())
            records.append(dict(container=container,remote=remote+'/'+name,before=str(before/name) if (before/name).exists() else None,after=str(after/name)))
        print(label,'PREFLIGHT_OK',list(changes),flush=True)
    (backup/'deployment.json').write_text(json.dumps(records,indent=2))
    import_dir='/tmp/utide-crm-r13-import-'+stamp
    run('docker','cp',str(backup/'channel'/'after'),GATEWAY+':'+import_dir)
    imports="""import {pathToFileURL} from 'node:url';
const base=process.argv[2]+'/dist/src/';
for(const name of ['utide-entry.mjs','save-intent.mjs','mail-review.mjs','save-grant.mjs','utide-conversation-channel.mjs'])await import(pathToFileURL(base+name));
console.log('SEND_CHANNEL_IMPORT_GRAPH_OK');
"""
    print(run('docker','exec','-i',GATEWAY,'node','--input-type=module','-',import_dir,input=imports),flush=True)
    for api in APIS:
        value=run('docker','exec',api,'python','-c',"import os;print(str(os.getenv('UTIDE_MAIL_SEND_ENABLED','0')).lower())")
        print(api,'mail_send_enabled='+value,flush=True)
        if api==APIS[1] and value in ('1','true','yes','on'):raise ValueError('Production sending must remain disabled; no settings were changed')
    rule_spec=importlib.util.spec_from_file_location('crm_r13_rules',release/'scripts/publish_crm_rules.py')
    rules=importlib.util.module_from_spec(rule_spec);rule_spec.loader.exec_module(rules)
    rule_changes=[]
    for index,workspace in enumerate(['/root/openclaw-data/workspace/wecom-crm','/root/openclaw-data/workspace/wecom-crm-production']):
        target_root=Path(workspace)
        if not target_root.is_dir():raise ValueError('Missing CRM workspace: '+workspace)
        rule_manifest,payloads=rules.plan(target_root)
        for name,data in payloads.items():
            target=target_root/name;before=target.read_bytes() if target.exists() else None
            if before==data:continue
            saved=backup/('rules-'+str(index))/'before'/name
            if before is not None:saved.parent.mkdir(parents=True,exist_ok=True);saved.write_bytes(before)
            rule_changes.append((target,before,data))
        print(target_root.name,'rules_version='+rule_manifest['version'],flush=True)
    if not args.apply:
        print('PREVIEW_OK: no runtime files changed, no restart or database writes.')
        return
    if not records and not rule_changes:
        print('ALREADY_APPLIED: no restart needed.');return
    # Pause gateway ingress before checking and changing the APIs.
    run('docker','stop',GATEWAY)
    touched=[];restarted=set();rules_touched=[]
    try:
        check_pending="""from app.db import get_connection
with get_connection() as conn,conn.cursor() as cur:
 cur.execute("SELECT count(*) FROM crm_intake_batches b CROSS JOIN LATERAL jsonb_array_elements(b.items) i WHERE b.state='approved' AND COALESCE((i->>'approved')::boolean,false) AND (i->'result' IS NULL OR i->'result'='null'::jsonb)")
 count=cur.fetchone()[0]
 assert count==0, 'Unfinished approved batch rows: '+str(count)
print('NO_PENDING_APPROVED_ROWS')
"""
        for api in APIS:print(api,run('docker','exec','-i',api,'python','-',input=check_pending),flush=True)
        # Compare every runtime file again before the first copy.
        for index,item in enumerate(records):
            current=backup/f'current-{index}'
            if item['before'] is None:
                state=run('docker','exec',item['container'],'sh','-c','if [ -e "$1" ]; then printf EXISTS; else printf ABSENT; fi','sh',item['remote'])
                if state!='ABSENT':raise ValueError('New target appeared since export: '+item['remote'])
            else:
                run('docker','cp',item['container']+':'+item['remote'],str(current))
                if current.read_bytes()!=Path(item['before']).read_bytes():raise ValueError('Runtime changed since export: '+item['remote'])
        probe="""import ast,json
from pathlib import Path
from app.db import get_connection
from app.crm.operations import similar_customers
from app.crm.identity_review import lookup_candidates
for path in ('app/leads/store.py','app/crm/operations.py','app/crm/batch.py','app/crm/errors.py'):
 ast.parse((Path('/app')/path).read_text())
with get_connection() as conn,conn.cursor() as cur:
 result=similar_customers(cur,'r12-2 deployment probe 84ef619b')
 assert result['state']=='ok','Duplicate lookup not available'
 with conn.cursor(row_factory=__import__('psycopg.rows',fromlist=['dict_row']).dict_row) as reader:
  lookup_candidates(reader,{'customer':{'customer_name':'r13 SQL probe a97e328b'}})
print('SOURCE_AND_DEFAULT_CURSOR_LOOKUP_OK')
"""
        for api in APIS:
            for item in records:
                if item['container']!=api:continue
                touched.append(item)
                run('docker','cp',item['after'],api+':'+item['remote'])
            restarted.add(api);run('docker','restart',api)
            for attempt in range(15):
                try:
                    print(api,run('docker','exec','-i',api,'python','-',input=probe),flush=True)
                    break
                except RuntimeError:
                    if attempt==14:raise
                    time.sleep(2)
        for item in records:
            if item['container']!=GATEWAY:continue
            touched.append(item)
            run('docker','cp',item['after'],GATEWAY+':'+item['remote'])
        for target,before,data in rule_changes:
            current=target.read_bytes() if target.exists() else None
            if current!=before:raise ValueError('CRM rules changed since preflight')
            rules_touched.append((target,before));target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
        # Verify exact installed bytes, including files on the gateway volume.
        for index,item in enumerate(records):
            current=backup/f'installed-{index}'
            run('docker','cp',item['container']+':'+item['remote'],str(current))
            if current.read_bytes()!=Path(item['after']).read_bytes():raise ValueError('Installed file mismatch: '+item['remote'])
        run('docker','start',GATEWAY)
        print('R13_FILES_DEPLOYED: open a new conversation and run business acceptance.',flush=True)
    except BaseException:
        print('Deployment stopped; restoring exported originals.',file=sys.stderr,flush=True)
        try:
            for target,before in reversed(rules_touched):
                if before is not None:target.write_bytes(before)
                elif target.exists():target.unlink()
            for item in reversed(touched):
                if item['before'] is not None:run('docker','cp',item['before'],item['container']+':'+item['remote'])
            for api in sorted(restarted):run('docker','restart',api)
            run('docker','start',GATEWAY)
            for index,item in enumerate(touched):
                if item['before'] is None:
                    current=backup/f'rollback-new-{index}'
                    run('docker','cp',item['container']+':'+item['remote'],str(current))
                    if current.read_bytes()!=Path(item['after']).read_bytes():raise ValueError('New file changed during deployment; manual recovery required')
                    run('docker','exec',item['container'],'sh','-c','rm -f -- "$1"','sh',item['remote'])
            print('ORIGINAL_FILES_RESTORED. Backup: '+str(backup),file=sys.stderr)
        except Exception as restore_error:
            print('RESTORE_INCOMPLETE: '+str(restore_error)+' Backup: '+str(backup),file=sys.stderr)
        raise

if __name__=='__main__':main()
