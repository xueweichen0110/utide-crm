"""Export actual source only for test/production comparison. No service or DB writes."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile


CODE = r'''
import hashlib,io,json,os,pathlib,sys,tarfile
root=pathlib.Path('/app'); files={}
allowed={'.py','.mjs','.js','.ts','.sql'}
for name in ('app','scripts','modules','sql','tests'):
    top=root/name
    if not top.exists():continue
    for current,dirs,names in os.walk(top):
        dirs[:]=sorted(d for d in dirs if d not in ('__pycache__','node_modules','.git','.private','data','logs','media'))
        for name in sorted(names):
            p=pathlib.Path(current)/name
            if p.is_symlink() or p.suffix not in allowed or not p.is_file():continue
            files[str(p.relative_to(root))]=p.read_bytes()
for name in ('scheduler_service.py','requirements.txt','requirements-dev.txt','dev/Dockerfile'):
    p=root/name
    if p.is_file() and not p.is_symlink():files[name]=p.read_bytes()
manifest={name:{'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)} for name,data in files.items()}
files['SOURCE-MANIFEST.json']=json.dumps(manifest,sort_keys=True,indent=2).encode()
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|gz') as archive:
    for name,data in sorted(files.items()):
        member=tarfile.TarInfo(name);member.size=len(data);member.mode=0o600
        archive.addfile(member,io.BytesIO(data))
'''

GATEWAY = r'''
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
const files={},seen=new Set(),deadline=Date.now()+35000;let scanned=0,truncated=false,bytes=0;
const add=p=>{try{const b=fs.readFileSync(p);files[p]={sha256:crypto.createHash('sha256').update(b).digest('hex'),base64:b.toString('base64')};}catch{}};
const plugin='/root/.openclaw/extensions/utide-crm-tools';
for(const name of ['dist/index.js','conversation.mjs','roster-review.mjs','crm-review.mjs','save-grant.mjs','turn-guard.mjs','review-card.mjs','review-renderer.mjs','bridge-routing.mjs'])add(plugin+'/'+name);
function walk(dir,depth=0){
 if(depth>12||Date.now()>deadline||scanned>60000||bytes>150000000){truncated=true;return;}
 let real;try{real=fs.realpathSync(dir);if(seen.has(real))return;seen.add(real);}catch{return;}
 let rows;try{rows=fs.readdirSync(real,{withFileTypes:true});}catch{return;}
 for(const row of rows){
  if(['.git','.private','logs','data','media','sessions','credentials','conversations','.utide-save-grants'].includes(row.name))continue;
  const p=path.join(real,row.name);let stat;try{stat=fs.statSync(p);}catch{continue;}
  if(stat.isDirectory()){walk(p,depth+1);continue;}
  scanned++;
  if(!stat.isFile()||!/[.](?:mjs|js)$/.test(row.name)||stat.size>3000000)continue;
  if(Date.now()>deadline||bytes>150000000){truncated=true;break;}
  bytes+=stat.size;let text;try{text=fs.readFileSync(p,'utf8');}catch{continue;}
  if(text.includes('confirmCRMReview')||text.includes('本次 CRM 确认无法核验')||
     /^utide-(?:entry|conversation|attachment-order|wecom-ui)[.]mjs$/.test(row.name))add(p);
 }
}
for(const root of ['/app/extensions','/root/.openclaw/extensions','/app/dist','/app/node_modules','/usr/local/lib/node_modules'])walk(root);
console.log(JSON.stringify({files,scanned,truncated}));
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-root', default='/root/utide-releases')
    args = parser.parse_args()
    out = Path(args.out_root) / ('mail-merge-baseline-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S'))
    out.mkdir(parents=True, mode=0o700, exist_ok=False)
    containers = {
        'test-api': 'utide-mail-test-api-1', 'production-api': 'utide-mail-production-api-1',
        'test-idle': 'utide-mail-test-mail-idle-1', 'production-idle': 'utide-mail-production-mail-idle-1',
    }
    report = {'read_only': True, 'containers': {}, 'scope': 'source only; no env, config secrets, mailbox or business rows'}
    for role, container in containers.items():
        info = json.loads(subprocess.check_output(['docker', 'inspect', container]))[0]
        env = dict(v.split('=', 1) for v in info['Config'].get('Env', []) if '=' in v)
        report['containers'][role] = {
            'container': container, 'image_id': info['Image'], 'tag': info['Config']['Image'],
            'flags': {k: env.get(k) for k in ('DB_NAME','UTIDE_MAIL_SEND_ENABLED',
                'UTIDE_MAIL_CRM_SYNC_ENABLED','UTIDE_MAIL_WORKBENCH_SYNC_ENABLED','CRM_SYNC_INTERVAL_SECONDS')},
        }
        result = subprocess.run(['docker','exec',container,'python','-c',CODE], capture_output=True, timeout=90)
        assert result.returncode == 0, role + ': source export failed; raw output suppressed'
        # Validate archive before retaining it; source names may not escape extraction root.
        with tarfile.open(fileobj=io.BytesIO(result.stdout), mode='r:gz') as archive:
            for member in archive.getmembers():
                assert member.isfile() and not member.name.startswith('/') and '..' not in Path(member.name).parts
            manifest = json.loads(archive.extractfile('SOURCE-MANIFEST.json').read())
        (out / (role + '-source.tar.gz')).write_bytes(result.stdout)
        print(role, info['Image'], 'source_files=', len(manifest), flush=True)

    result = subprocess.run(['docker','exec','-i','openclaw_20260312','node','--input-type=module','-'],
                            input=GATEWAY, text=True, capture_output=True, timeout=65)
    if result.returncode == 0:
        gateway = json.loads(result.stdout)
        source = out / 'gateway-source'
        source.mkdir(mode=0o700)
        mapping = {}
        for n, (original, item) in enumerate(sorted(gateway['files'].items())):
            data = base64.b64decode(item['base64'])
            assert hashlib.sha256(data).hexdigest() == item['sha256']
            name = str(n).zfill(3) + '-' + Path(original).name
            (source / name).write_bytes(data)
            mapping[original] = {'file':name, 'sha256':item['sha256']}
        (source / 'PATHS.json').write_text(json.dumps(mapping, ensure_ascii=False, indent=2))
        report['gateway'] = {'scanned':gateway['scanned'], 'truncated':gateway['truncated'], 'sources':mapping}
        print('gateway selected source files=', len(mapping), 'scan_truncated=', gateway['truncated'], flush=True)
    else:
        report['gateway'] = {'error':'source discovery failed; do not assume files absent'}
        print('Gateway source discovery failed; API baselines retained', flush=True)
    (out / 'BASELINE.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    sums = []
    for p in sorted(out.rglob('*')):
        if p.is_file():
            sums.append(hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + p.relative_to(out).as_posix() + '\n')
    (out / 'SHA256SUMS').write_text(''.join(sums))
    archive_path = Path(str(out) + '.tar.gz')
    with tarfile.open(archive_path, 'w:gz') as archive:
        archive.add(out, arcname=out.name)
    digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    Path(str(archive_path)+'.sha256').write_text(digest+'  '+archive_path.name+'\n')
    print('PACKAGE='+str(archive_path))
    print('SHA256='+digest)
    print('No configuration, service, database or mailbox changed')


if __name__ == '__main__':
    main()
