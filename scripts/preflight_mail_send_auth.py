"""Read-only, aggregate actual API/channel/workspace conflicts before installation."""
import argparse,hashlib,json,subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def digest(data):return hashlib.sha256(data.replace(b'\r\r\n',b'\n').replace(b'\r\n',b'\n')).hexdigest()
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--api-container',action='append',required=True)
    p.add_argument('--channel-dir',required=True)
    p.add_argument('--business-plugin',required=True)
    p.add_argument('--workspace',action='append',required=True)
    a=p.parse_args();issues=[]
    backend=json.loads((ROOT/'backend-manifest.json').read_text())
    probe="""import sys,json,hashlib
from pathlib import Path
manifest=json.load(sys.stdin);out=[]
for name,entry in manifest.items():
 p=Path('/app')/name
 try:
  data=p.read_bytes().replace(b'\\r\\r\\n',b'\\n').replace(b'\\r\\n',b'\\n')
  value=hashlib.sha256(data).hexdigest()
  if value not in [entry['after'],*entry['accepted']]:out.append(name+': unknown baseline')
 except OSError:out.append(name+': missing/unreadable')
print(json.dumps(out))
"""
    for container in a.api_container:
        result=subprocess.run(['docker','exec','-i',container,'python','-c',probe],
            input=json.dumps(backend),text=True,capture_output=True,timeout=30)
        if result.returncode:issues.append(container+': probe failed')
        else:
            try:issues.extend(container+': '+v for v in json.loads(result.stdout))
            except ValueError:issues.append(container+': invalid probe output')
    for name,entry in json.loads((ROOT/'unified-channel-manifest.json').read_text()).items():
        target=Path(a.channel_dir)/name
        if target.is_symlink():issues.append('channel '+name+': symlink');continue
        if not target.exists():
            if not entry.get('allow_create'):issues.append('channel '+name+': missing')
        elif digest(target.read_bytes()) not in [entry['after'],*entry['accepted']]:
            issues.append('channel '+name+': unknown baseline')
    for name,entry in json.loads((ROOT/'business-plugin-manifest.json').read_text()).items():
        target=Path(a.business_plugin)/name
        if not target.is_file():issues.append('business '+name+': missing')
        elif digest(target.read_bytes()) not in [entry['after'],*entry['accepted']]:issues.append('business '+name+': unknown baseline')
    try:
        from scripts.install_mail_conversation import patch_monitor
        patch_monitor((Path(a.channel_dir)/'dist/src/monitor.js').read_text())
    except Exception as error:issues.append('channel monitor: '+type(error).__name__)
    for folder in a.workspace:
        for name,entry in json.loads((ROOT/'workspace-manifest.json').read_text()).items():
            target=Path(folder)/name
            if not target.exists():issues.append('workspace '+folder+'/'+name+': missing');continue
            data=target.read_bytes()
            if name=='AGENTS.md':
                start=b'<!-- UTIDE_SALES_SCOPE_V2 -->';end=b'<!-- /UTIDE_SALES_SCOPE_V2 -->'
                if data.count(start)!=1 or data.count(end)!=1:
                    issues.append('workspace '+folder+'/'+name+': unknown managed section');continue
                data=data[data.index(start):data.index(end)+len(end)]
            value=hashlib.sha256(data.replace(b'\r\n',b'\n').strip()).hexdigest()
            if value not in [entry['after'],*entry.get('accepted',[])]:issues.append('workspace '+folder+'/'+name+': unknown baseline')
    for issue in issues:print('CONFLICT '+issue)
    print('conflicts='+str(len(issues)))
    raise SystemExit(bool(issues))
if __name__=='__main__':main()
