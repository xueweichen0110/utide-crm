"""Export only allowlisted CRM source from a running API; no DB access or restart."""
import argparse,hashlib,json,subprocess
from pathlib import Path
FILES=('app/api.py','app/leads/store.py','app/crm/operations.py','app/crm/batch.py','app/crm/models.py')

def export(container,output,run=subprocess.run):
    output=Path(output)
    if output.exists():raise ValueError('Output already exists; choose a new directory to preserve the baseline')
    contents={}
    for name in FILES:
        result=run(['docker','exec',container,'cat','/app/'+name],capture_output=True,check=True,timeout=20)
        compile(result.stdout,name,'exec')
        contents[name]=result.stdout
    output.mkdir(parents=True)
    manifest={}
    for name,data in contents.items():
        target=output/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
        manifest[name]={'sha256':hashlib.sha256(data).hexdigest(),'md5':hashlib.md5(data).hexdigest()}
    (output/'MANIFEST.json').write_text(json.dumps({'container':container,'files':manifest},indent=2),encoding='utf-8')
    return manifest

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--container',choices=['utide-mail-production-api-1','utide-mail-test-api-1'],default='utide-mail-production-api-1')
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    print(json.dumps(export(args.container,args.output),indent=2))
