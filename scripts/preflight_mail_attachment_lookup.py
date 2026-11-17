"""Aggregate all two-file baseline failures without writing or displaying data."""
import argparse,hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser();p.add_argument('--api-container',required=True,action='append');p.add_argument('--channel-dir',required=True)
    a=p.parse_args();errors=[]
    manifest=json.loads((ROOT/'backend-manifest.json').read_text())
    code="""import sys,json,hashlib
from pathlib import Path
out=[]
for name,entry in json.load(sys.stdin).items():
 try:
  data=(Path('/app')/name).read_bytes().replace(b'\\r\\r\\n',b'\\n').replace(b'\\r\\n',b'\\n')
  if hashlib.sha256(data).hexdigest() not in [entry['after'],*entry['accepted']]:out.append(name+': unknown baseline')
 except OSError:out.append(name+': missing/unreadable')
print(json.dumps(out))
"""
    for container in a.api_container:
        try:
            result=subprocess.run(['docker','exec','-i',container,'python','-c',code],input=json.dumps(manifest),text=True,capture_output=True,timeout=30)
            if result.returncode:errors.append(container+': probe failed')
            else:errors.extend(container+': '+v for v in json.loads(result.stdout))
        except Exception as error:errors.append(container+': '+type(error).__name__)
    try:
        from scripts.install_unified_channel import build_plan
        build_plan(a.channel_dir)
    except Exception as error:errors.append('channel: '+str(error))
    for error in errors:print('CONFLICT '+error)
    print('conflicts='+str(len(errors)))
    raise SystemExit(bool(errors))
if __name__=='__main__':main()
