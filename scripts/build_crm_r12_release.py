"""Build the r12 review candidate from existing packaging and known r10-1 baselines."""
import hashlib,json
from pathlib import Path
from scripts.build_shared_crm_release import bundle,normal,digest
from scripts.build_mail_html_browserless_release import archive_files
ROOT=Path(__file__).resolve().parents[1]
NAME='utide-crm-unified-20261103-r12-1'

def payload():
    baseline=archive_files(ROOT/'outputs/utide-unified-20261031-r10-1.tar.gz')
    production=archive_files(ROOT/'outputs/utide-unified-20261031-r9.tar.gz')
    files={};backend={}
    for name in ['app/leads/store.py','app/crm/batch.py','app/crm/operations.py','app/crm/errors.py','app/mail/sales_intake.py','scripts/run_mail_sales_intake.py']:
        data=normal((ROOT/name).read_bytes());compile(data,name,'exec')
        files['backend/'+name]=data
        old=production.get(name)
        backend[name]={'after':digest(data),'accepted':[digest(old)] if old else [],'allow_create':old is None}
    files['backend-release-manifest.json']=json.dumps(backend,indent=2).encode()
    dockerfile='deploy/mail-idle/Dockerfile'
    data=normal((ROOT/dockerfile).read_bytes())
    original=b'\n'.join(line for line in data.split(b'\n') if not any(line.startswith(('COPY '+name+' ').encode()) for name in ('app/mail/sales_intake.py','app/mail/engagement.py','app/leads/store.py','scripts/run_mail_sales_intake.py')))
    files['backend/'+dockerfile]=data
    backend[dockerfile]={'after':digest(data),'accepted':[digest(original)],'allow_create':False}
    files['backend-release-manifest.json']=json.dumps(backend,indent=2).encode()
    from scripts.crm_function_patch import functions,fingerprint,segment
    function_spec={}
    targets={'app/api.py':['preview_crm_batch','crm_batch_action','preview_crm_intake','confirm_crm_intake'],
             'app/mail/idle.py':['sync_pending'],'app/mail/engagement.py':['business','summarize','excluded']}
    for name,names in targets.items():
        source=normal((ROOT/name).read_bytes()).decode();nodes=functions(source);entries={}
        prior_local=source
        if name=='app/mail/idle.py':
            start=prior_local.index('                try:\n                    from app.mail.sales_intake import sync_sales_mail')
            end=prior_local.index('                try:\n                    from app.mail.cleanup import CleanupRepository',start)
            prior_local=prior_local[:start]+prior_local[end:]
        if name=='app/mail/engagement.py':
            prior_local=prior_local.replace("def business(row):return not excluded(row)","def business(row):return metadata(row).get('mail_classification') not in EXCLUDED")
            prior_local=prior_local.replace("if not excluded(row)}","if metadata(row).get('mail_classification') not in EXCLUDED}")
        for function in names:
            accepted=[]
            for previous in [production,baseline]:
                if name in previous:
                    old_node=functions(previous[name].decode()).get(function)
                    if old_node:accepted.append(fingerprint(old_node))
            if name.startswith('app/mail/') and function!='excluded':
                accepted.append(fingerprint(functions(prior_local)[function]))
            entries[function]={'source':segment(source,nodes[function]),'after':fingerprint(nodes[function]),
                               'accepted':sorted(set(accepted)),'allow_create':not bool(accepted)}
        function_spec[name]=entries
    files['backend-function-patches.json']=json.dumps(function_spec,indent=2).encode()

    from scripts.crm_channel_payload import channel_payload
    helpers={}
    for target,data in channel_payload(ROOT).items():
        out='channel/'+target;files[out]=data
        previous=baseline.get('channel-payload/'+target)
        helpers[target]={'source':out,'after':digest(data),'accepted':[digest(previous)] if previous else [],'allow_create':previous is None}
    monitors=json.loads(baseline['monitor-baselines.json'])['accepted']
    from scripts.install_mail_conversation import patch_monitor as conversation_patch
    from scripts.patch_attachment_order import patch_monitor as attachment_patch
    from scripts.patch_crm_review_cards import patch_monitor as card_patch
    from tests import test_conversation_patch as fixtures
    fixture=fixtures.ConversationPatchTests()
    try:
        raw=conversation_patch(fixture.monitor()).replace('batchId:mailBatch?.batch_id || null','batchId:mailBatch?.batch_id || mailBatch?.file_id || null')
        for source in [raw,attachment_patch(raw)]:
            if digest(source.encode()) in monitors:
                monitors.append(digest(card_patch(attachment_patch(source)).encode()))
    finally:fixture.doCleanups()
    files['channel-release-manifest.json']=json.dumps({'monitor_accepted':monitors,'helpers':helpers},indent=2).encode()
    names=['scripts/export_crm_intake_baseline.py','scripts/apply_crm_unified_backend.py','scripts/crm_function_patch.py','scripts/run_mail_sales_intake.py','docs/crm-unified-r12-20261103.md','scripts/install_crm_r12_channel.py','scripts/install_shared_crm_channel.py','scripts/patch_crm_review_cards.py','scripts/patch_attachment_order.py','scripts/patch_wecom_ui.py','scripts/apply_shared_crm_backend.py','scripts/publish_crm_rules.py',
           'openclaw-handoff/workspace/wecom-crm/skills/utide-lead-customer-management/SKILL.md',
           'docs/crm-r12-delivery-20261103.md','docs/superpowers/specs/2026-11-03-crm-r12-design.md','docs/superpowers/plans/2026-11-03-crm-r12.md']
    for name in names:files[name]=normal((ROOT/name).read_bytes())
    for name in ('test_crm_api_contract.py','test_crm_batch_states.py','test_crm_orphan_history_baseline.py',
                 'test_mail_sales_intake.py','test_crm_function_patch.py','test_crm_card_patch.py','test_crm_r12_release.py',
                 'test_conversation.mjs','test_crm_review.mjs','test_review_card.mjs','test_review_renderer.mjs','test_intake_normalization.mjs'):
        files['tests/'+name]=normal((ROOT/'tests'/name).read_bytes())
    files['VERIFICATION.json']=(ROOT/'docs/crm-unified-verification-20261103.json').read_bytes()
    files['tests/README.md']='测试源用于审阅；完整回归在原仓库运行，部分测试依赖既有官方通道夹具和冻结发布包。不要在生产环境直接运行测试目录；部署仅使用明确的预检/安装脚本。'.encode()
    plugin=ROOT/'utide-crm-tools';meta=json.loads((plugin/'package.json').read_text());members={}
    for name in ['package.json',*meta['files']]:
        path=plugin/name
        for item in (path.rglob('*') if path.is_dir() else [path]):
            if item.is_file():members['package/'+item.relative_to(plugin).as_posix()]=item.read_bytes()
    files['utide-crm-tools-'+meta['version']+'.tgz']=bundle(members)
    files['RELEASE.json']=json.dumps({'release':NAME,'plugin':meta['version'],'deployed':False,'status':'candidate awaiting PostgreSQL and WeCom acceptance','limitations':['20 ordinary rows fit three pages in synthetic tests; long rows can require more pages; quote area needs live WeCom acceptance','sales-mail decisions are conservative rules; ambiguous company/role waits for review','mailbox auto-intake is opt-in and requires historical cutoff and product terms','live server baseline, PG concurrency and WeCom rendering require acceptance']},indent=2).encode()
    files['SHA256SUMS']=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n' for name,data in sorted(files.items())).encode()
    return files

if __name__=='__main__':
    files=payload();out=ROOT/'outputs'/(NAME+'.tar.gz')
    with out.open('xb') as target:target.write(bundle({NAME+'/'+name:data for name,data in files.items()}))
    checksum=hashlib.sha256(out.read_bytes()).hexdigest()
    Path(str(out)+'.sha256').write_text(checksum+'  '+out.name+'\n',encoding='ascii')
    print(json.dumps({'path':str(out),'files':len(files),'sha256':checksum}))
