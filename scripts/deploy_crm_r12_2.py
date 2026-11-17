"""Server-side r12-2 deployment. Default: export and preflight only."""
import argparse,hashlib,importlib.util,json,shutil,subprocess,sys,time
from datetime import datetime
from pathlib import Path

PACKAGE_SHA='01574e701ff4074b641aa5d0dfa024407ff228084aa6609d24b582a0f20af960'
GATEWAY='openclaw_20260312'
APIS=['utide-mail-test-api-1','utide-mail-production-api-1']

def run(*args,input=None):
    result=subprocess.run(args,input=input,text=True,capture_output=True)
    if result.returncode:raise RuntimeError('Command failed: '+' '.join(args)+'\n'+result.stderr[-2000:])
    return result.stdout.strip()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-dir',required=True)
    parser.add_argument('--archive',required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args();release=Path(args.release_dir).resolve()
    if hashlib.sha256(Path(args.archive).read_bytes()).hexdigest()!=PACKAGE_SHA:
        raise ValueError('Archive SHA256 mismatch')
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
    backup=Path('/root/utide-backups/crm-r12')/('batch-card-'+stamp)
    backup.mkdir(parents=True,exist_ok=False,mode=0o700)
    surfaces=[(api,'/app','backend',api) for api in APIS]+[(GATEWAY,channel,'channel','channel'),(GATEWAY,tools,'tools','tools')]
    records=[]
    print('Backup and staging:',backup,flush=True)
    for container,remote,group,label in surfaces:
        before=backup/label/'before';after=backup/label/'after'
        for name in manifest[group]:
            dest=before/name;dest.parent.mkdir(parents=True,exist_ok=True)
            run('docker','cp',container+':'+remote+'/'+name,str(dest))
        shutil.copytree(before,after)
        changes=prepare.plan(after,group)
        for name,data in changes.items():
            (after/name).write_bytes(data)
            if name.endswith(('.mjs','.js')):
                run('docker','exec','-i',GATEWAY,'node','--input-type=module','--check',input=data.decode())
            records.append(dict(container=container,remote=remote+'/'+name,before=str(before/name),after=str(after/name)))
        print(label,'PREFLIGHT_OK',list(changes),flush=True)
    (backup/'deployment.json').write_text(json.dumps(records,indent=2))
    if not args.apply:
        print('PREVIEW_OK: no runtime files changed, no restart or database writes.')
        return
    if not records:
        print('ALREADY_APPLIED: no restart needed.');return
    # Pause gateway ingress before checking and changing the APIs.
    run('docker','stop',GATEWAY)
    touched=[];restarted=set()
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
            run('docker','cp',item['container']+':'+item['remote'],str(current))
            if current.read_bytes()!=Path(item['before']).read_bytes():raise ValueError('Runtime changed since export: '+item['remote'])
        probe="""import ast,json
from pathlib import Path
from app.db import get_connection
from app.crm.operations import similar_customers
for path in ('app/leads/store.py','app/crm/operations.py','app/crm/batch.py','app/crm/errors.py'):
 ast.parse((Path('/app')/path).read_text())
with get_connection() as conn,conn.cursor() as cur:
 result=similar_customers(cur,'r12-2 deployment probe 84ef619b')
 assert result['state']=='ok','Duplicate lookup not available'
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
        # Verify exact installed bytes, including files on the gateway volume.
        for index,item in enumerate(records):
            current=backup/f'installed-{index}'
            run('docker','cp',item['container']+':'+item['remote'],str(current))
            if current.read_bytes()!=Path(item['after']).read_bytes():raise ValueError('Installed file mismatch: '+item['remote'])
        run('docker','start',GATEWAY)
        print('R12_2_FILES_DEPLOYED: open a new conversation and run business acceptance.',flush=True)
    except BaseException:
        print('Deployment stopped; restoring exported originals.',file=sys.stderr,flush=True)
        try:
            for item in reversed(touched):run('docker','cp',item['before'],item['container']+':'+item['remote'])
            for api in sorted(restarted):run('docker','restart',api)
            run('docker','start',GATEWAY)
            print('ORIGINAL_FILES_RESTORED. Backup: '+str(backup),file=sys.stderr)
        except Exception as restore_error:
            print('RESTORE_INCOMPLETE: '+str(restore_error)+' Backup: '+str(backup),file=sys.stderr)
        raise

if __name__=='__main__':main()
