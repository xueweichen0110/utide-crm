"""Build reviewable CRM increment with checksum manifests; no production side effects."""
import hashlib,io,json,tarfile
from pathlib import Path
from scripts.build_mail_html_browserless_release import archive_files
from scripts.patch_attachment_order import patch_monitor as attachment_patch
from scripts.install_mail_conversation import patch_monitor as conversation_patch
ROOT=Path(__file__).resolve().parents[1]
NAME='utide-shared-crm-20261102-r1'
def normal(data):return data.replace(b'\r\n',b'\n')
def digest(data):return hashlib.sha256(normal(data)).hexdigest()
def bundle(members):
    out=io.BytesIO()
    with tarfile.open(fileobj=out,mode='w:gz') as archive:
        for name,data in sorted(members.items()):
            entry=tarfile.TarInfo(name);entry.size=len(data);entry.mtime=0;entry.mode=0o644;archive.addfile(entry,io.BytesIO(data))
    return out.getvalue()

def payload():
    baseline=archive_files(ROOT/'outputs/utide-unified-20261031-r8.tar.gz')
    files={};manifest={}
    names=set(json.loads(baseline['backend-manifest.json']))
    names.update(p.relative_to(ROOT).as_posix() for p in (ROOT/'app/crm').glob('*.py'))
    names.update(['app/leads/service.py','app/leads/store.py','app/sync_engine.py'])
    for name in sorted(names):
        data=normal((ROOT/name).read_bytes());files['backend/'+name]=data
        if name.endswith('.py'):compile(data,name,'exec')
        accepted=[digest(baseline[name])] if name in baseline else []
        manifest[name]={'after':digest(data),'accepted':accepted,'allow_create':name not in baseline}
    files['backend-release-manifest.json']=json.dumps(manifest,indent=2).encode()
    helpers={}
    sources={
      'dist/src/attachment-order.mjs':'modules/wecom_entry/runtime/attachment-order.mjs',
      'dist/src/utide-bridge-routing.mjs':'utide-crm-tools/bridge-routing.mjs',
      'dist/src/conversation.mjs':'utide-crm-tools/conversation.mjs',
      'dist/src/customer-query.mjs':'modules/wecom_entry/runtime/customer-query.mjs',
      'dist/src/utide-conversation-channel.mjs':'modules/wecom_entry/runtime/conversation-channel.mjs',
      'dist/src/utide-entry.mjs':'modules/wecom_entry/runtime/entry.mjs',
    }
    old_manifest=json.loads(baseline['unified-channel-manifest.json'])
    for target,source in sources.items():
        data=normal((ROOT/source).read_bytes()).replace(b"'../../../utide-crm-tools/bridge-routing.mjs'",b"'./utide-bridge-routing.mjs'").replace(b"'../../../utide-crm-tools/conversation.mjs'",b"'./conversation.mjs'").replace(b"'../../../utide-crm-tools/mail-review.mjs'",b"'./mail-review.mjs'").replace(b"'./entry.mjs'",b"'./utide-entry.mjs'")
        out='channel/'+target;files[out]=data
        old=old_manifest.get(target,{})
        helpers[target]={'source':out,'after':digest(data),'accepted':[old['after']] if old else [],'allow_create':not bool(old)}
    monitors=set()
    # Captured known official builds only; no wildcard acceptance or force switch.
    for path in [ROOT/'.private/wecom-progress-actual/dist/src/monitor.js',ROOT/'dist/utide-wecom-progress-20261023-v3/payload/dist/src/monitor.js']:
        if path.is_file():
            try:
                raw=conversation_patch(path.read_text(encoding='utf-8')).replace('batchId:mailBatch?.batch_id || null','batchId:mailBatch?.batch_id || mailBatch?.file_id || null')
                updated=attachment_patch(raw)
                monitors.update([digest(raw.encode()),digest(updated.encode())])
            except ValueError:pass
    from tests.test_conversation_patch import ConversationPatchTests
    fixture=ConversationPatchTests()
    try:
        raw=conversation_patch(fixture.monitor()).replace('batchId:mailBatch?.batch_id || null','batchId:mailBatch?.batch_id || mailBatch?.file_id || null')
        monitors.update([digest(raw.encode()),digest(attachment_patch(raw).encode())])
    finally:fixture.doCleanups()
    files['channel-release-manifest.json']=json.dumps({'monitor_accepted':sorted(monitors),'helpers':helpers},indent=2).encode()
    for name in ('scripts/apply_shared_crm_backend.py','scripts/install_shared_crm_channel.py','scripts/patch_attachment_order.py','scripts/patch_wecom_ui.py','scripts/publish_crm_rules.py','scripts/inspect_crm_rules_refresh.py'):
        files[name]=normal((ROOT/name).read_bytes())
    for name in ('crm_operation_previews.sql','crm_intake_batches.sql','crm_lead_registration_previews.sql'):files['sql/'+name]=normal((ROOT/'sql'/name).read_bytes())
    skill='openclaw-handoff/workspace/wecom-crm/skills/utide-lead-customer-management/SKILL.md';files[skill]=normal((ROOT/skill).read_bytes())
    for name in ['shared-crm-batch-attachment-refresh-20261102.md','superpowers/plans/2026-11-02-shared-crm.md']:files['docs/'+name]=normal((ROOT/'docs'/name).read_bytes())
    for path in (ROOT/'tests').glob('test_*.py'):
        if any(tag in path.name for tag in ('crm_','attachment_order','customer_query','ten_sales')):files['tests/'+path.name]=normal(path.read_bytes())
    for name in ('test_attachment_order.mjs','test_crm_review.mjs','test_native_rules_refresh.mjs','test_customer_query_turn.mjs'):files['tests/'+name]=normal((ROOT/'tests'/name).read_bytes())
    plugin=ROOT/'utide-crm-tools';meta=json.loads((plugin/'package.json').read_text());members={}
    for name in ['package.json',*meta['files']]:
        path=plugin/name
        for item in (path.rglob('*') if path.is_dir() else [path]):
            if item.is_file():members['package/'+item.relative_to(plugin).as_posix()]=item.read_bytes()
    files['utide-crm-tools-'+meta['version']+'.tgz']=bundle(members)
    files['RELEASE.json']=json.dumps({'release':NAME,'deployed':False,'verification':{'python':77,'node':27,'plugin':40},'native_openclaw':'2026.9.5 local sources only','monitor_baselines':len(monitors),'unverified':['real PostgreSQL migrations/concurrency','live WeCom event ordering','two existing real sales sessions refresh','10-user full object acceptance','server monitor fingerprint and settings'],'scope':'CRM incremental candidate; shared backend includes existing r8 modules and must pass exact-baseline preflight'},indent=2).encode()
    files['SHA256SUMS']=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n' for name,data in sorted(files.items())).encode()
    return files
if __name__=='__main__':
    files=payload();output=ROOT/'outputs'/(NAME+'.tar.gz')
    output.parent.mkdir(exist_ok=True)
    with output.open('xb') as out:out.write(bundle({NAME+'/'+name:data for name,data in files.items()}))
    checksum=hashlib.sha256(output.read_bytes()).hexdigest()
    Path(str(output)+'.sha256').write_text(checksum+'  '+output.name+'\n',encoding='ascii')
    print(json.dumps({'path':str(output),'files':len(files),'sha256':checksum}))
