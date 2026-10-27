"""Unified server-test release. Same payload for test and production; no live config."""
import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
from scripts.build_mail_optimization_v4 import collect
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-mail-release-20261026-v5-r4'


def normalized_text(data):
    return data.decode('utf-8').replace('\r\r\n','\n').replace('\r\n','\n')

RUNTIME_TEST_MODULES=[
    'tests.test_mail_auto_save','tests.test_mail_batch','tests.test_mail_batch_api',
    'tests.test_mail_batch_postgres','tests.test_mail_batch_preview','tests.test_mail_batch_store',
    'tests.test_mail_batch_xlsx','tests.test_mail_future_sync','tests.test_mail_idle',
    'tests.test_mail_pilot','tests.test_mail_pilot_api','tests.test_mail_pilot_postgres',
    'tests.test_mail_research','tests.test_mail_research_prune','tests.test_mail_standalone','tests.test_mail_terminal_binding',
    'tests.test_mail_token_receipt','tests.test_mail_user_limit']


def runtime_assets():
    resources=['materials/mail-batch/邮件名单模板.xlsx','scripts/migrate_sales_leads.py',
        'scripts/migrate_mail_batches.py','scripts/migrate_mail_research.py','scripts/prune_mail_research.py',
        'sql/018_sales_leads.sql','sql/019_mail_batches.sql','sql/023_mail_research_jobs.sql',
        'tests/test_sales_leads_postgres.py']
    files={name:(ROOT/name).read_bytes() for name in resources}
    files['run_runtime_tests.py']=(ROOT/'scripts/run_mail_runtime_tests.py').read_bytes()
    required=resources+['app/mail/research.py','app/mail/research_store.py']
    required += [m.replace('.','/')+'.py' for m in RUNTIME_TEST_MODULES]+['tests/__init__.py']
    files['RUNTIME_TESTS.json']=json.dumps({'modules':RUNTIME_TEST_MODULES,
        'required_files':required,'scope':'Business runtime; source-build and production-migration tests run separately in the development checkout.'},indent=2).encode()
    return files


def source_tree_archive(source):
    """Return source as a temporary rootless tar when input is a release package."""
    required=['app/mail/setup.py','app/mail/pilot.py','app/mail/batch.py','app/mail/setup_api.py','scripts/bind_mail_account.py']
    with tarfile.open(source,'r:*') as archive:
        names={item.name for item in archive.getmembers() if item.isfile()}
        if all(name in names for name in required):return None
        setup=next((name for name in names if name.endswith('/app/mail/setup.py')),None)
        if not setup:raise ValueError('无法在 server-source 中找到 app/mail/setup.py')
        prefix=setup[:-len('app/mail/setup.py')]
        missing=[name for name in required if prefix+name not in names]
        if missing:raise ValueError('server-source 缺少文件：'+', '.join(missing))
        fd,temp_name=tempfile.mkstemp(prefix='utide-v5-source-',suffix='.tar.gz')
        os.close(fd)
        with tarfile.open(temp_name,'w:gz') as normalized:
            for name in required:
                data=archive.extractfile(prefix+name).read()
                info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o600
                normalized.addfile(info,io.BytesIO(data))
    return Path(temp_name)

APPLY='''import argparse,hashlib,json
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--image-build',action='store_true');a=p.parse_args()
base=Path(__file__).resolve().parent;root=Path(a.root).resolve()
manifest=json.loads((base/'backend-manifest.json').read_text());plan={}
def digest(data):return hashlib.sha256(data.decode('utf-8').replace('\\r\\r\\n','\\n').replace('\\r\\n','\\n').encode()).hexdigest()
for name,entry in manifest.items():
 target=root/name;data=(base/name).read_bytes()
 if target.is_symlink() or not target.resolve().is_relative_to(root):raise SystemExit('Unsafe target: '+name)
 if hashlib.sha256(data).hexdigest()!=entry['after']:raise SystemExit('Package mismatch: '+name)
 if entry.get('accepted') and digest(target.read_bytes()) not in entry['accepted']:
  raise SystemExit('Base differs; do not bypass preflight: '+name)
 if name.endswith('.py'):compile(data,name,'exec')
 plan[name]=data
if a.image_build:
 for name,data in plan.items():
  target=root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
print(json.dumps({'mode':'image-build' if a.image_build else 'preview','files':len(plan)}))
'''


def build(server_source,name=NAME):
    files=collect()
    files.update(runtime_assets())
    files['app/mail/research.py']=(ROOT/'app/mail/research.py').read_bytes()
    files['app/mail/research_store.py']=(ROOT/'app/mail/research_store.py').read_bytes()
    files['tests/__init__.py']=b''
    files['tests/test_sales_leads_postgres.py']=(ROOT/'tests/test_sales_leads_postgres.py').read_bytes()
    files['docs/mail-release-v5-server-test.md']=(ROOT/'docs/mail-release-v5-server-test.md').read_bytes()
    files['docs/company-research-batch-optimization-20261026.md']=(ROOT/'docs/company-research-batch-optimization-20261026.md').read_bytes()
    files['docs/mail-overseas-research-deployment-20261026.md']=(ROOT/'docs/mail-overseas-research-deployment-20261026.md').read_bytes()
    files['docs/OpenClaw业务助手架构与开发技术需求.md']=(ROOT/'docs/OpenClaw业务助手架构与开发技术需求.md').read_bytes()
    files['docs/superpowers/plans/2026-10-26-browserless-research-fallback.md']=(ROOT/'docs/superpowers/plans/2026-10-26-browserless-research-fallback.md').read_bytes()
    files['docs/Docker镜像开发与部署入门指南.md']=(ROOT/'docs/Docker镜像开发与部署入门指南.md').read_bytes()
    for name_in_repo in ('compose.mail-test.yml','compose.mail-production.yml','.env.mail-test.example','.env.mail-production.example'):
        files[name_in_repo]=(ROOT/name_in_repo).read_bytes()
    files['scripts/build_mail_release_v5.py']=Path(__file__).read_bytes()
    files['README.md']=files['docs/mail-overseas-research-deployment-20261026.md']
    normalized_source=source_tree_archive(server_source)
    source=normalized_source or Path(server_source)
    try:
        accepted={}
        with tarfile.open(source) as archive:
            for target in ('app/mail/setup.py','app/mail/pilot.py','app/mail/batch.py','app/mail/setup_api.py','scripts/bind_mail_account.py'):
                member=archive.extractfile(target)
                if member is None:raise ValueError('server-source 缺少文件：'+target)
                accepted[target]=[hashlib.sha256(member.read()).hexdigest()]
    finally:
        if normalized_source:normalized_source.unlink(missing_ok=True)
    backend={name:{'after':hashlib.sha256(data).hexdigest(),
        'accepted':accepted.get(name,[])} for name,data in files.items()
        if name.startswith(('app/','modules/iqs_search/','openclaw-handoff/workspace/','materials/','sql/'))
        or name in ('scripts/bind_mail_account.py','scripts/migrate_mail_research.py','scripts/prune_mail_research.py')}
    for target,entry in backend.items():
        if entry['accepted']:entry['accepted'].append(hashlib.sha256(normalized_text(files[target]).encode()).hexdigest())
    files['backend-manifest.json']=json.dumps(backend,indent=2).encode()
    files['apply_backend.py']=APPLY.encode()
    files['Dockerfile.backend']=b'ARG BASE_IMAGE\nFROM ${BASE_IMAGE}\nCOPY . /opt/utide-v5/\nRUN python /opt/utide-v5/apply_backend.py --root /app --image-build\n'
    plugin=['package.json','openclaw.plugin.json','dist/index.js','bridge-routing.mjs','bridge-routing.d.mts',
        'save-grant.mjs','save-grant.d.mts','turn-guard.mjs','turn-guard.d.mts',
        'README.md','DEPLOYMENT-NOTES.zh-CN.md']
    files['plugin/openclaw-plugin-utide-crm-tools-0.1.8.tgz']=archive_bytes({
        'package/'+name:(ROOT/'utide-crm-tools'/name).read_bytes() for name in plugin})
    files['SHA256SUMS']=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in sorted(files.items())).encode()
    output=ROOT/'dist'/(name+'.tar.gz')
    with output.open('xb') as stream:stream.write(archive_bytes({name+'/'+n:v for n,v in files.items()}))
    output.with_suffix(output.suffix+'.sha256').write_text(hashlib.sha256(output.read_bytes()).hexdigest()+'  '+output.name+'\n',encoding='ascii')
    print(output,len(files),'files')


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('--server-source',required=True)
    p.add_argument('--name',default=NAME)
    a=p.parse_args()
    build(a.server_source,a.name)
