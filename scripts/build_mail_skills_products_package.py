"""Build the two mail skills + exact user product reference; never overwrite releases."""
import hashlib
import json
from pathlib import Path
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
RELEASE='utide-mail-skills-products-20261021-v1'
SKILLS=ROOT/'openclaw-handoff/workspace/wecom-crm/skills'


def payload():
    files={}
    for name in ('utide-first-contact-email','utide-inquiry-reply'):
        for p in sorted((SKILLS/name).rglob('*.md')):
            files['skills/'+p.relative_to(SKILLS).as_posix()]=p.read_bytes()
    product=files['skills/utide-first-contact-email/references/products.md']
    assert files['skills/utide-inquiry-reply/references/products.md']==product
    files['README.md']=(ROOT/'docs/mail-skills-products-update.md').read_bytes()
    files['Utide_产品介绍.md']=product
    for kind,base in [('api','utide-mail-leads-batch:20261021-lockfix-v2'),('idle','utide-mail-idle:20261021-lockfix-v2')]:
        files['Dockerfile.'+kind]=(f'FROM {base}\nCOPY skills/utide-first-contact-email/ /app/openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/\n').encode()
    files['install-workspace-skills.sh']=(ROOT/'deploy/mail-skills/install-workspace-skills.sh').read_bytes().replace(b'\r\n',b'\n')
    files['RELEASE.json']=(json.dumps(dict(release=RELEASE,first_contact='1.5',inquiry_reply='1.0',
        product_sha256=hashlib.sha256(product).hexdigest(),backend_changes=False,
        source='User supplied Utide_产品介绍.md; exact byte copy',real_reply_acceptance=False),ensure_ascii=False,indent=2)+'\n').encode()
    files['SHA256SUMS']=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in sorted(files.items())).encode()
    return files


def build():
    files=payload()
    output=ROOT/'dist'/(RELEASE+'.tar.gz')
    content=archive_bytes({RELEASE+'/'+name:data for name,data in files.items()})
    with output.open('xb') as stream: stream.write(content)
    digest=hashlib.sha256(content).hexdigest()
    with output.with_name(output.name+'.sha256').open('x',encoding='ascii') as stream:
        stream.write(f'{digest}  {output.name}\n')
    print(json.dumps(dict(path=str(output),files=len(files),bytes=len(content),sha256=digest),ensure_ascii=False))


if __name__=='__main__': build()
