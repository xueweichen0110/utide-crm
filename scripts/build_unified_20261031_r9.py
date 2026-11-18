"""Unified r7: mail attachments/cleanup/filtering, CRM projection (opt-in) and refreshed materials."""
import hashlib,json,subprocess
from pathlib import Path
from scripts.build_mail_html_browserless_release import archive_files,apply_script
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-unified-20261031-r9'
SKIP={'utide-mail-conversation-20261031-r1.tar.gz','utide-company-research-20261027-r1.tar.gz',
 'utide-mail-sending-20261030-r1.tar.gz','utide-mail-smtp-plain-20261030-r2.tar.gz',
 'utide-mail-draft-presence-20261030-r3.tar.gz','utide-mail-release-20261026-v5-r4.tar.gz',
 'utide-wecom-task-display-20261027-r1.tar.gz','utide-wecom-v5-compact-rules-20261024-r1.tar.gz',
 'utide-mail-html-browserless-20261026-r3.tar.gz'}
EXPLICIT=('app/api.py','app/company_research.py','app/research_runner.py','app/research_quality.py',
 'app/document_files.py','app/document_parsers.py','app/wecom_client.py',
 'app/mail/auto_save.py','app/mail/pilot.py','app/mail/research.py','app/mail/research_store.py',
 'app/mail/batch_xlsx.py','scripts/prune_mail_research.py','scripts/mail_crm_sync.py')

EXPLICIT += tuple(p.relative_to(ROOT).as_posix() for p in (ROOT/'app/crm').glob('*.py')) + ('app/leads/service.py','app/leads/store.py','app/sync_engine.py')

def normal(b):return b.replace(b'\r\r\n',b'\n').replace(b'\r\n',b'\n')
def digest(b):return hashlib.sha256(normal(b)).hexdigest()
def installer_digest(b):return hashlib.sha256(b.replace(b'\r\n',b'\n').strip()).hexdigest()

def head_digest(name):
 try:return digest(subprocess.run(['git','show','HEAD:'+name],cwd=ROOT,check=True,capture_output=True).stdout)
 except Exception:return None

def baselines():
 out=[]
 for directory in ('dist','outputs'):
  for path in sorted((ROOT/directory).glob('*.tar.gz')):
   if path.name in SKIP or path.name.startswith(NAME):continue
   checksum=Path(str(path)+'.sha256')
   if not checksum.exists():continue
   if hashlib.sha256(path.read_bytes()).hexdigest()!=checksum.read_text().split()[0]:raise ValueError('Baseline mismatch: '+path.name)
   try:out.append(archive_files(path))
   except ValueError:print('skip unparsed baseline:',path.name)
 return out

def payload():
 base=baselines()
 conversation=archive_files(ROOT/'outputs/utide-mail-conversation-20261031-r1.tar.gz')
 files=dict(conversation);files.pop('SHA256SUMS',None)
 backend=set(json.loads(conversation['backend-manifest.json']))
 for b in base:backend.update(json.loads(b.get('backend-manifest.json',b'{}')))
 backend.update(EXPLICIT)
 backend.update(p.relative_to(ROOT).as_posix() for p in (ROOT/'app/mail').glob('*.py'))
 backend.update(p.relative_to(ROOT).as_posix() for p in (ROOT/'modules/iqs_search').glob('*.mjs') if not p.name.endswith('.test.mjs'))
 backend.add('modules/document_reader/pdf.mjs')
 backend={n for n in backend if n.startswith(('app/','scripts/')) or (n.startswith(('modules/iqs_search/','modules/document_reader/')) and n.endswith('.mjs') and not n.endswith('.test.mjs'))}
 # Inherit deployed mail fixes from the actual base image; do not overwrite another chat's mail module.
 crm_backend={'app/api.py','app/sync_engine.py','app/leads/service.py','app/leads/store.py'}
 crm_backend.update(p.relative_to(ROOT).as_posix() for p in (ROOT/'app/crm').glob('*.py'))
 backend.intersection_update(crm_backend)
 manifest={}
 for name in sorted(backend):
  data=normal((ROOT/name).read_bytes());files[name]=data;accepted=set()
  for b in base:
   if name in b:accepted.add(digest(b[name]))
   entry=json.loads(b.get('backend-manifest.json',b'{}')).get(name,{})
   accepted.update(x for x in [entry.get('before'),entry.get('after'),*entry.get('accepted',[])] if isinstance(x,str) and len(x)==64)
  accepted.discard(digest(data))
  known=head_digest(name)
  if not accepted and known:accepted.add(known)
  before=None if not accepted else sorted(accepted)[0]
  manifest[name]={'before':before,'after':digest(data),'accepted':sorted(accepted)}
 for name in list(files):
  if name.startswith('app/') and name not in crm_backend:del files[name]
 files['backend-manifest.json']=json.dumps(manifest,indent=2).encode();files['apply_backend.py']=apply_script()
 files['Dockerfile.backend']=b'ARG BASE_IMAGE\nFROM ${BASE_IMAGE}\nCOPY . /opt/utide-unified/\nRUN python /opt/utide-unified/apply_backend.py --root /app --image-build\n'
 for name in list(files):
  if name.startswith(('tests/','scripts/','modules/wecom_entry/','utide-crm-tools/','openclaw-handoff/')) and (ROOT/name).is_file():files[name]=normal((ROOT/name).read_bytes())
 for name in ('scripts/install_unified_channel.py','scripts/install_mail_conversation.py','scripts/install_mail_conversation_workspace.py',
 'modules/wecom_entry/tools/patch_channel.py','openclaw-handoff/channel-ui/utide-mail-batch.mjs',
 'tests/test_document_files.py','tests/test_research_quality.py','tests/test_company_research.py','tests/test_mail_batch_xlsx.py',
 'tests/test_wecom_mail_batch.mjs','modules/wecom_entry/tests/test_entry.mjs','scripts/migrate_mail_sending.py','scripts/migrate_company_research.py','scripts/migrate_mail_research.py','sql/025_mail_send_actions.sql','sql/026_mail_send_batches.sql','compose.research-quality.yml',
 '.env.mail-test.example','.env.mail-production.example','openclaw-handoff/openclaw.config.sanitized.json'):
  files[name]=normal((ROOT/name).read_bytes())
 for p in (ROOT/'modules/iqs_search').glob('*.test.mjs'):files[p.relative_to(ROOT).as_posix()]=normal(p.read_bytes())

  # Workspace rules, research/mail Skills and their reference materials ship together.
 workspace={}
 managed=[('skills/utide-lead-customer-management/SKILL.md','openclaw-handoff/workspace/wecom-crm/skills/utide-lead-customer-management/SKILL.md'),('AGENTS.md','modules/wecom_entry/runtime/AGENTS.fragment.md'),
  ('skills/utide-company-research/SKILL.md','openclaw-handoff/workspace/wecom-crm/skills/utide-company-research/SKILL.md'),
  ('skills/utide-first-contact-email/SKILL.md','openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/SKILL.md'),
  ('skills/utide-first-contact-email/references/company.md','openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/company.md'),
  ('skills/utide-first-contact-email/references/customer-profile.md','openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/customer-profile.md'),
  ('skills/utide-first-contact-email/references/email-guidelines.md','openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/email-guidelines.md'),
  ('skills/utide-first-contact-email/references/products.md','openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/products.md'),
  ('skills/utide-first-contact-email/references/sales-workflow.md','openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/sales-workflow.md'),
  ('skills/utide-inquiry-reply/SKILL.md','openclaw-handoff/workspace/wecom-crm/skills/utide-inquiry-reply/SKILL.md'),
  ('skills/utide-inquiry-reply/references/company.md','openclaw-handoff/workspace/wecom-crm/skills/utide-inquiry-reply/references/company.md'),
  ('skills/utide-inquiry-reply/references/email-guidelines.md','openclaw-handoff/workspace/wecom-crm/skills/utide-inquiry-reply/references/email-guidelines.md'),
  ('skills/utide-inquiry-reply/references/products.md','openclaw-handoff/workspace/wecom-crm/skills/utide-inquiry-reply/references/products.md')]
 managed=[item for item in managed if item[0]=='skills/utide-lead-customer-management/SKILL.md']
 for name,source in managed:
  data=(ROOT/source).read_bytes();files[source]=data
  after=installer_digest(data);accepted=set()
  for b in base:
   for key in (source,'workspace/'+source,name):
    if key in b:accepted.add(installer_digest(b[key]))
   entry=json.loads(b.get('workspace-manifest.json',b'{}')).get(name,{})
   accepted.update(x for x in [entry.get('after'),*entry.get('accepted',[])] if isinstance(x,str) and len(x)==64)
  accepted.discard(after)
  workspace[name]={'source':source,'after':after,'accepted':sorted(accepted),'allow_create':name=='skills/utide-lead-customer-management/SKILL.md'}
 files['workspace-manifest.json']=json.dumps(workspace,indent=2).encode()
 targets={'dist/src/attachment-order.mjs':'modules/wecom_entry/runtime/attachment-order.mjs',
 'dist/src/customer-query.mjs':'modules/wecom_entry/runtime/customer-query.mjs',
 'dist/src/utide-bridge-routing.mjs':'utide-crm-tools/bridge-routing.mjs',
 'dist/src/utide-entry.mjs':'modules/wecom_entry/runtime/entry.mjs',
 'dist/src/mail-review.mjs':'utide-crm-tools/mail-review.mjs',
 'dist/src/save-grant.mjs':'modules/wecom_entry/runtime/save-grant.mjs','dist/src/save-intent.mjs':'modules/wecom_entry/runtime/save-intent.mjs',
 'dist/src/conversation.mjs':'utide-crm-tools/conversation.mjs','dist/src/utide-conversation-channel.mjs':'modules/wecom_entry/runtime/conversation-channel.mjs',
 'dist/src/utide-mail-batch.mjs':'openclaw-handoff/channel-ui/utide-mail-batch.mjs'}
 targets={name:source for name,source in targets.items() if name.endswith(('attachment-order.mjs','customer-query.mjs','utide-bridge-routing.mjs','conversation.mjs','utide-conversation-channel.mjs'))}
 channel={}
 for target,source in targets.items():
  def relocate(data):
   if target.endswith('customer-query.mjs'):return data.replace(b"'../../../utide-crm-tools/bridge-routing.mjs'",b"'./utide-bridge-routing.mjs'")
   if target.endswith('utide-entry.mjs'):return data.replace(b"'../../../utide-crm-tools/mail-review.mjs'",b"'./mail-review.mjs'")
   if target.endswith('utide-mail-batch.mjs'):return data.replace(b"'../../utide-crm-tools/bridge-routing.mjs'",b"'./utide-bridge-routing.mjs'")
   if target.endswith('utide-conversation-channel.mjs'):return data.replace(b"'../../../utide-crm-tools/conversation.mjs'",b"'./conversation.mjs'").replace(b"'./entry.mjs'",b"'./utide-entry.mjs'")
   return data
  data=normal(relocate((ROOT/source).read_bytes()));out='channel-payload/'+target;files[out]=data;accepted=set()
  for b in base:
   for key in (source,target,'channel/'+source,'payload/'+target,'channel/payload/'+target,'channel-payload/'+target):
    if key in b:accepted.add(digest(relocate(b[key])))
   for key in ('channel-manifest.json','unified-channel-manifest.json'):
    entry=json.loads(b.get(key,b'{}')).get(target,{})
    accepted.update(x for x in [entry.get('after'),*entry.get('accepted',[])] if x)
  if target.endswith('utide-entry.mjs'):accepted.add('3538c9e38e82abe6a7c28a37fdccef0f20a2bffbc220e26a4f7b5d8882d136a7')
  channel[target]={'source':out,'after':digest(data),'accepted':sorted(accepted),'allow_create':('conversation' in target or 'mail-review' in target or target.endswith(('attachment-order.mjs','customer-query.mjs','utide-bridge-routing.mjs')))}
 files['unified-channel-manifest.json']=json.dumps(channel,indent=2).encode()
 plugin=ROOT/'utide-crm-tools';meta=json.loads((plugin/'package.json').read_text());members={}
 for name in ['package.json',*meta['files']]:
  path=plugin/name
  for item in (path.rglob('*') if path.is_dir() else [path]):
   if item.is_file():members['package/'+item.relative_to(plugin).as_posix()]=normal(item.read_bytes()) if item.suffix in ('.mjs','.js','.ts','.mts','.json','.map','.md') else item.read_bytes()
 for name in list(files):
  if name.startswith('utide-crm-tools-') and name.endswith('.tgz'):del files[name]
 files['utide-crm-tools-'+meta['version']+'.tgz']=archive_bytes(members)
 for name in ('company-decision-maker-research-20261030.md','document-reader-design-20261031.md','document-parser-reuse-audit-20261031.md',
  'mail-conversation-deploy-20261031.md','mail-conversation-scope-20261031.md','mail-sending-deployment-20261030.md',
  'mail-crm-projection-20261031.md'):
  files['docs/'+name]=normal((ROOT/'docs'/name).read_bytes())
 files['README.md']=normal((ROOT/'docs/unified-deploy-20261102-r9.md').read_bytes())
 for name in ('scripts/patch_attachment_order.py','scripts/publish_crm_rules.py','scripts/inspect_crm_rules_refresh.py',
   'sql/crm_operation_previews.sql','sql/crm_intake_batches.sql','sql/crm_lead_registration_previews.sql',
   'docs/shared-crm-batch-attachment-refresh-20261102.md','docs/handoff-prompt-crm-confirm-paging-20261102.md',
   'utide-crm-tools/src/index.ts','utide-crm-tools/src/index.test.ts','utide-crm-tools/src/conversation.test.ts',
   'tests/test_unified_crm_r9_release.py','tests/test_crm_batch_resume.py','tests/test_attachment_order_patch.py','tests/test_crm_rule_release.py',
   'tests/test_crm_independent_intake.py','tests/test_crm_intake_extraction.py','tests/test_crm_sync_uncertain.py',
   'tests/test_attachment_order.mjs','tests/test_crm_review.mjs','tests/test_native_rules_refresh.mjs','tests/test_customer_query_turn.mjs'):
  files[name]=normal((ROOT/name).read_bytes())
 from tests.test_conversation_patch import ConversationPatchTests
 from scripts.patch_attachment_order import patch_monitor as attachment_patch
 from scripts.install_mail_conversation import patch_monitor as conversation_patch
 fixture=ConversationPatchTests()
 try:
  raw=conversation_patch(fixture.monitor()).replace('batchId:mailBatch?.batch_id || null','batchId:mailBatch?.batch_id || mailBatch?.file_id || null')
  accepted=[digest(raw.encode()),digest(attachment_patch(raw).encode())]
 finally:fixture.doCleanups()
 files['monitor-baselines.json']=json.dumps({'accepted':sorted(set(accepted))},indent=2).encode()
 files['RELEASE.json']=json.dumps({'release':NAME,'plugin_version':meta['version'],'server_deployed':False,
 'scope':['CRM-only backend overwrite manifest; existing mail preserved','independent CRM intake and bounded batch resume','attachment receive ordering','native rule refresh preflight and company publish','paged exception summaries with backend scope binding'],
 'crm_projection':'existing server setting preserved; no SMTP or CRM switch changed',
 'mail_backend':'not in CRM overwrite manifest; inherited unchanged from the actual deployed base image',
 'verification':{'python':85,'node':29,'plugin':56,'typescript':'compiled; full final artifact checks follow'},
 'selected_mail_baseline':{'release':'utide-mail-draft-replace-20261102-r2','sha256':'85595cdcfe995f9708159645ddf424875af17c2abc2f70d4be1cb4db31eb4152','evidence':'user selected r2 package; actual server deployment not independently verified'},
 'verification_limits':'synthetic/local only; no PG migration or live deployment performed',
 'unverified':['live WeCom/OpenClaw','real IQS/Browserless','Docling service and OCR','real mailbox and PostgreSQL',
  'WeCom mail CRM table fields and row permissions','clawpdf fast path inside API image']},indent=2).encode()
 files['SHA256SUMS']=''.join(hashlib.sha256(v).hexdigest()+'  '+k+'\n' for k,v in sorted(files.items())).encode()
 return files

if __name__=='__main__':
 files=payload();out=ROOT/'outputs'/(NAME+'.tar.gz');out.parent.mkdir(exist_ok=True)
 with out.open('xb') as f:f.write(archive_bytes({NAME+'/'+n:v for n,v in files.items()}))
 Path(str(out)+'.sha256').write_text(hashlib.sha256(out.read_bytes()).hexdigest()+'  '+out.name+'\n',encoding='ascii')
 print(str(out));print('files',len(files));print('sha256',hashlib.sha256(out.read_bytes()).hexdigest())
