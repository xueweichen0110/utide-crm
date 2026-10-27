"""Curated development snapshot, excluding live configuration, state and old releases."""
import hashlib
import json
from pathlib import Path
import tarfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-development-source-20261024-v5-r2'
SOURCE_DIRS=('app','modules','scripts','tests','sql','utide-crm-tools',
    'openclaw-handoff','docs','deploy','dev','database','mcp','materials')
EXCLUDED_PARTS={'.private','.git','.codex','.agents','.aws','.obsidian','.idea',
    '.venv','venv','node_modules','__pycache__','logs','data','archive','bak'}
EXTENSIONS={'.py','.mjs','.js','.ts','.mts','.json','.md','.sql','.yml','.yaml',
    '.txt','.sh','.example','.whl','.xlsx'}
ROOT_NAMES={'.dockerignore','.gitignore','.node-version','.python-version',
    '.env.example','.env.mail-test.example','.env.mail-production.example',
    'Dockerfile','README.md','ACCESS_CONTROL.md','package.json','package-lock.json',
    'requirements.txt','requirements-dev.txt','init.sql'}


def permitted(relative):
    if any(part in EXCLUDED_PARTS for part in relative.parts):return False
    if any(part.startswith('.env') and not part.endswith('.example') for part in relative.parts):return False
    if relative.name.endswith(('.bak','.dump','.backup','.log')):return False
    if relative.suffix=='.whl':return relative.as_posix()=='deploy/mail-idle/wheels/imapclient-3.1.0-py2.py3-none-any.whl'
    if relative.suffix=='.xlsx':return relative.as_posix()=='materials/mail-batch/邮件名单模板.xlsx'
    return relative.suffix in EXTENSIONS or relative.name in {'Dockerfile','.dockerignore','utide-mail-test-sync'}


def collect(root=ROOT):
    files={}
    for folder in SOURCE_DIRS:
        directory=root/folder
        if not directory.exists():continue
        for path in directory.rglob('*'):
            relative=path.relative_to(root)
            if path.is_symlink() or not path.is_file() or not permitted(relative):continue
            if not path.resolve().is_relative_to(root.resolve()):raise ValueError('Unsafe source path')
            files[relative.as_posix()]=path.read_bytes()
    for path in root.iterdir():
        if path.is_symlink() or not path.is_file():continue
        if path.name in ROOT_NAMES or (path.suffix in {'.py','.mjs'} and not path.name.startswith('.')) or (path.name.startswith(('compose.','docker-compose')) and path.suffix in {'.yml','.yaml'}):
            files[path.name]=path.read_bytes()
    return files


def build():
    from scripts.build_mail_release_v5 import runtime_assets
    files=collect()
    # Exact resources and explicit runtime test entry, no historic archive tests by default.
    files.update(runtime_assets())
    files['tests/__init__.py']=b''
    files['DEV_SOURCE_README.md']=(ROOT/'docs/development-source-layout-20261024.md').read_bytes()
    baseline=ROOT/'dist/utide-mail-release-20261024-v5-r1.tar.gz'
    comparison={'baseline_archive_available':baseline.exists()}
    if baseline.exists():
        same=[];different=[]
        with tarfile.open(baseline) as archive:
            for member in archive.getmembers():
                relative='/'.join(member.name.split('/')[1:])
                if not member.isfile() or relative not in files:continue
                if not relative.startswith(('app/','modules/iqs_search/','modules/wecom_entry/runtime/','modules/wecom_entry/tools/','openclaw-handoff/workspace/')):continue
                old=archive.extractfile(member).read()
                (same if old==files[relative] else different).append(relative)
        comparison.update({'identical_files':same,'local_differences':different})
    metadata={
        'snapshot':NAME,'date':'2026-10-24','timezone':'Asia/Shanghai',
        'kind':'Local development source snapshot, not a server backup or deployable release',
        'server_evidence':'Administrator outputs in this conversation; no direct server access',
        'known_runtime':{'test_api':'utide-mail-api:20261024-v5-r1-test',
            'production_api':'utide-mail-api:20261024-v5-r1-production','crm_plugin':'0.1.6'},
        'pending_acceptance':['real own-mailbox draft save','current-batch IQS enrichment',
            'all three production mailbox listeners','native tool bypass policy'],
        'release_comparison':comparison,
        'files':{name:hashlib.sha256(data).hexdigest() for name,data in sorted(files.items())},
    }
    files['SOURCE_SNAPSHOT.json']=json.dumps(metadata,ensure_ascii=False,indent=2).encode()
    files['SHA256SUMS']=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n'
        for name,data in sorted(files.items())).encode()
    output=ROOT/'dist'/(NAME+'.zip')
    with zipfile.ZipFile(output,'x',compression=zipfile.ZIP_DEFLATED) as archive:
        for name,data in sorted(files.items()):archive.writestr(NAME+'/'+name,data)
    output.with_suffix('.zip.sha256').write_text(hashlib.sha256(output.read_bytes()).hexdigest()+'  '+output.name+'\n',encoding='utf-8')
    print(json.dumps({'output':str(output),'files':len(files),'bytes':output.stat().st_size,
        'release_comparison':comparison},ensure_ascii=False))


if __name__=='__main__':build()
