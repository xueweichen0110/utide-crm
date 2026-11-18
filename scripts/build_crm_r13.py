"""Freeze a new candidate; never rebuild or overwrite a published archive name."""
import hashlib,json
from pathlib import Path
from scripts.build_shared_crm_release import bundle,normal,digest
from scripts.build_mail_html_browserless_release import archive_files
from scripts.crm_channel_payload import channel_payload
from scripts.crm_function_patch import functions,fingerprint,segment
ROOT=Path(__file__).resolve().parents[1]
NAME='utide-crm-lifecycle-20261103-r13-1'

def payload():
    r12=archive_files(ROOT/'outputs/utide-crm-unified-20261103-r12-1.tar.gz')
    r122=archive_files(ROOT/'outputs/utide-crm-batch-card-20261103-r12-2.tar.gz')
    histories=[archive_files(ROOT/'outputs'/name) for name in ['utide-unified-20261031-r9.tar.gz','utide-unified-20261031-r10-1.tar.gz']]
    files={};manifest={group:{} for group in ['backend','channel','tools']}
    def add(group,target,data,priors=(),allow_create=False):
        source='payload/'+group+'/'+target;data=normal(data);files[source]=data
        manifest[group][target]={'source':source,'after':digest(data),'accepted':sorted({digest(x) for x in priors}),'allow_create':allow_create}
    for name in ['app/leads/store.py','app/crm/operations.py','app/crm/batch.py','app/crm/errors.py','app/crm/activities.py','app/crm/opportunities.py','app/crm/identity_review.py','app/crm/relations.py']:
        priors=[entry[name] for entry in histories if name in entry]
        for source in [r12,r122]:
            for key in ['backend/'+name,'payload/backend/'+name]:
                if key in source:priors.append(source[key])
        add('backend',name,(ROOT/name).read_bytes(),priors,allow_create=name.endswith(('identity_review.py','relations.py')))
    targets={'app/api.py':['review_crm_identity'],
             'app/sync_engine.py':['get_pending_opportunities','_validate_opportunity','get_pending_sales_activities','get_sales_activity_by_code','_validate_sales_activity','_validate_related_customers']}
    patches={}
    for name,names in targets.items():
        source=normal((ROOT/name).read_bytes()).decode();nodes=functions(source);entries={}
        for func in names:
            accepted=[]
            for previous in histories:
                if name in previous:
                    node=functions(previous[name].decode()).get(func)
                    if node:accepted.append(fingerprint(node))
            entries[func]={'source':segment(source,nodes[func]),'after':fingerprint(nodes[func]),'accepted':sorted(set(accepted)),'allow_create':not accepted}
        patches[name]=entries;manifest['backend'][name]={'mode':'functions'}
    files['FUNCTIONS.json']=json.dumps(patches,indent=2).encode()
    for target,data in channel_payload().items():
        priors=[]
        for source,key in [(r122,'payload/channel/'+target),(r12,'channel/'+target)]:
            if key in source:priors.append(source[key])
        reviewed=ROOT/'outputs/crm-r12-channel-reviewed'/target
        if reviewed.exists():priors.append(reviewed.read_bytes())
        add('channel',target,data,priors)
    monitor=r122['payload/channel/dist/src/monitor.js']
    old=b'type=${error?.name||"Error"}`'
    new=b'type=${error?.name||"Error"} substage=${error?.utideStage||"unclassified"} code=${error?.utideCode||"unclassified"}`'
    if monitor.count(old)!=1:raise ValueError('Monitor log baseline mismatch')
    add('channel','dist/src/monitor.js',monitor.replace(old,new),[monitor])
    import io,tarfile
    with tarfile.open(fileobj=io.BytesIO(r12['utide-crm-tools-0.1.17.tgz'])) as archive:
        plugin={item.name.removeprefix('package/'):archive.extractfile(item).read() for item in archive.getmembers() if item.isfile()}
    for name in ['dist/index.js','conversation.mjs','conversation.d.mts','review-card.mjs','review-renderer.mjs']:
        priors=[plugin[name]]
        key='payload/tools/'+name
        if key in r122:priors.append(r122[key])
        source=ROOT/'outputs/crm-r13-compiled/index.js' if name=='dist/index.js' else ROOT/'utide-crm-tools'/name
        add('tools',name,source.read_bytes(),priors)
    files['MANIFEST.json']=json.dumps(manifest,indent=2).encode()
    for target,source in [('prepare.py','scripts/prepare_crm_r13.py'),('function_patch.py','scripts/crm_function_patch.py'),('deploy.py','scripts/deploy_crm_r13.py'),('scripts/publish_crm_rules.py','scripts/publish_crm_rules.py'),('audit_crm_relationships.py','scripts/audit_crm_relationships.py'),('README.md','docs/crm-r13-deployment-20261103.md'),('openclaw-handoff/workspace/wecom-crm/skills/utide-lead-customer-management/SKILL.md','openclaw-handoff/workspace/wecom-crm/skills/utide-lead-customer-management/SKILL.md')]:
        files[target]=normal((ROOT/source).read_bytes())
    files['RELEASE.json']=json.dumps({'release':NAME,'plugin_base':'0.1.17','mode':'fingerprinted source overlay','deployed':False,'acceptance':'20-company PG and webhook verification required after test deployment','production_mail_sending':'unchanged; must remain disabled','database_migration':False},indent=2).encode()
    files['SHA256SUMS']=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in sorted(files.items())).encode()
    return files

if __name__=='__main__':
    files=payload();target=ROOT/'outputs'/f'{NAME}.tar.gz'
    with target.open('xb') as out:out.write(bundle({NAME+'/'+name:data for name,data in files.items()}))
    checksum=hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_name(target.name+'.sha256').write_text(f'{checksum}  {target.name}\n')
    print(target);print(checksum)
