"""Merge the Browserless overlay onto the currently deployed HTML-draft release."""
import hashlib
import json
from pathlib import Path
import tarfile

from scripts.build_unified_mail_package import archive_bytes
from scripts.build_mail_usage_compact import digest

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-mail-html-browserless-20261026-r3'
IMAGE_VERSION='20261026-html-browserless-r3'
HTML_ARCHIVE=ROOT/'dist/utide-mail-html-draft-20261026-r2.tar.gz'
BROWSERLESS_ARCHIVE=ROOT/'dist/utide-mail-release-20261026-v5-r5.tar.gz'
BASE_ARCHIVE=ROOT/'dist/utide-mail-release-20261026-v5-r4.tar.gz'
OLDER_BASE_ARCHIVE=ROOT/'dist/utide-mail-release-20261024-v5-r1.tar.gz'


def archive_files(path):
    with tarfile.open(path,'r:*') as archive:
        files={}
        roots=set()
        for item in archive.getmembers():
            if not item.isfile():continue
            parts=Path(item.name).parts
            if len(parts)<2 or '..' in parts or Path(item.name).is_absolute():raise ValueError('Unsafe release member')
            roots.add(parts[0]);files['/'.join(parts[1:])]=archive.extractfile(item).read()
        if len(roots)!=1:raise ValueError('Expected one release root')
        return files


def apply_script():
    return '''import argparse,hashlib,json
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--image-build',action='store_true');a=p.parse_args()
base=Path(__file__).resolve().parent;root=Path(a.root).resolve();manifest=json.loads((base/'backend-manifest.json').read_text());plan={}
def normalized(data):return hashlib.sha256(data.decode('utf-8').replace('\\r\\r\\n','\\n').replace('\\r\\n','\\n').encode()).hexdigest()
for name,entry in manifest.items():
 target=root/name;data=(base/name).read_bytes()
 if target.is_symlink() or not target.resolve().is_relative_to(root):raise SystemExit('Unsafe target: '+name)
 if hashlib.sha256(data).hexdigest()!=entry['after']:raise SystemExit('Package mismatch: '+name)
 if target.exists():
  if hashlib.sha256(target.read_bytes()).hexdigest()!=entry['after'] and normalized(target.read_bytes()) not in entry['accepted']:
   raise SystemExit('Base differs; do not bypass preflight: '+name)
 elif entry['before'] is not None:raise SystemExit('Base file missing; do not bypass preflight: '+name)
 plan[name]=data
if a.image_build:
 for name,data in plan.items():
  target=root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
print(json.dumps({'mode':'image-build' if a.image_build else 'preview','files':len(plan)}))
'''.encode()


def payload():
    if not all(path.is_file() for path in (HTML_ARCHIVE,BROWSERLESS_ARCHIVE,BASE_ARCHIVE,OLDER_BASE_ARCHIVE)):
        raise ValueError('Required HTML, Browserless, v5-r1, and v5-r4 release archives are missing')
    html=archive_files(HTML_ARCHIVE);browserless=archive_files(BROWSERLESS_ARCHIVE)
    base=archive_files(BASE_ARCHIVE);older_base=archive_files(OLDER_BASE_ARCHIVE)
    files={}
    module_names=sorted(name for name in browserless if name.startswith('modules/iqs_search/'))
    if not module_names or 'modules/iqs_search/browserless.mjs' not in module_names:
        raise ValueError('Browserless module payload is incomplete')
    manifest={}
    for name in module_names:
        data=browserless[name];old=base.get(name);older=older_base.get(name)
        files[name]=data
        accepted=[]
        for known in (older,old):
            if known is not None:
                value=digest(known)
                if value not in accepted:accepted.append(value)
        manifest[name]={'before':hashlib.sha256(older).hexdigest() if older is not None else None,
            'after':hashlib.sha256(data).hexdigest(),
            'accepted':accepted}
    files['backend-manifest.json']=json.dumps(manifest,indent=2).encode()
    files['apply_backend.py']=apply_script()
    files['Dockerfile.backend']=(b'ARG BASE_IMAGE\nFROM ${BASE_IMAGE}\nCOPY . /opt/utide-html-browserless/\n'
        b'RUN python /opt/utide-html-browserless/apply_backend.py --root /app --image-build\n')

    for name in ('utide-first-contact-email','utide-inquiry-reply','utide-company-research'):
        skill=f'openclaw-handoff/workspace/wecom-crm/skills/{name}/SKILL.md'
        if skill not in html and skill not in browserless:raise ValueError('Skill missing: '+skill)
        source=html if skill in html else browserless
        files[skill]=source[skill]
    for name in ('modules/wecom_entry/tools/install_mail_skills.py','scripts/patch_wecom_ui.py',
                 'scripts/__init__.py','modules/wecom_entry/tools/__init__.py'):
        source=ROOT/name
        if source.is_file():files[name]=source.read_bytes()
    prepare=ROOT/'scripts/prepare_mail_acceptance_fix.py'
    files['scripts/prepare_mail_acceptance_fix.py']=prepare.read_bytes()
    files['scripts/mail_operations.py']=(ROOT/'scripts/mail_operations.py').read_bytes()
    files['scripts/enable_mail_browserless.py']=(ROOT/'scripts/enable_mail_browserless.py').read_bytes()
    files['tests/test_enable_mail_browserless.py']=(ROOT/'tests/test_enable_mail_browserless.py').read_bytes()
    files['scripts/build_mail_html_browserless_release.py']=Path(__file__).read_bytes()
    files['scripts/__init__.py']=b''
    files['RELEASE.json']=json.dumps({'release':NAME,'base_image':'utide-mail-api:20261026-html-draft-r1-{environment}',
        'image_version':IMAGE_VERSION,'scope':'Browserless IQS fetch fallback, preserving deployed HTML draft code and Skills',
        'database_migration_required':False,'production_deployed':False},indent=2).encode()
    files['README.md']=(ROOT/'docs/mail-html-browserless-deployment-20261026.md').read_bytes()
    files['docs/mail-html-browserless-deployment-20261026.md']=files['README.md']
    files['SHA256SUMS']=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n' for name,data in sorted(files.items())).encode()
    return files


def build():
    files=payload();output=ROOT/'dist'/(NAME+'.tar.gz')
    with output.open('xb') as stream:stream.write(archive_bytes({NAME+'/'+name:data for name,data in files.items()}))
    Path(str(output)+'.sha256').write_text(hashlib.sha256(output.read_bytes()).hexdigest()+'  '+output.name+'\n',encoding='ascii')
    print(json.dumps({'output':str(output),'files':len(files),'image_version':IMAGE_VERSION}))


if __name__=='__main__':build()
