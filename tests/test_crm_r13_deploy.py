import importlib.util,io,json,tempfile,unittest
from contextlib import redirect_stdout,redirect_stderr
from pathlib import Path
from unittest.mock import patch
from scripts.build_crm_r13 import payload,ROOT
from scripts.build_mail_html_browserless_release import archive_files

class R13DeploymentTests(unittest.TestCase):
    def test_preview_apply_and_failure_restore(self):
        files=payload();manifest=json.loads(files['MANIFEST.json'])
        old=archive_files(ROOT/'outputs/utide-unified-20261031-r10-1.tar.gz');r12=archive_files(ROOT/'outputs/utide-crm-unified-20261103-r12-1.tar.gz');r122=archive_files(ROOT/'outputs/utide-crm-batch-card-20261103-r12-2.tar.gz')
        import tarfile
        with tarfile.open(fileobj=io.BytesIO(r12['utide-crm-tools-0.1.17.tgz'])) as a:plugin={i.name.removeprefix('package/'):a.extractfile(i).read() for i in a.getmembers() if i.isfile()}
        channel='/root/.openclaw/npm/reviewed/node_modules/@wecom/wecom-openclaw-plugin';gateway='openclaw_20260312';apis=['utide-mail-test-api-1','utide-mail-production-api-1']
        base={}
        for group,entries in manifest.items():
            for name,item in entries.items():
                if item.get('allow_create'):continue
                if item.get('mode')=='functions':data=(b'from fastapi import FastAPI,Request\napp=FastAPI()\n' if name=='app/api.py' else old[name])
                elif group=='backend':data=r122.get('payload/backend/'+name,old.get(name))
                elif group=='tools':data=r122.get('payload/tools/'+name,plugin[name])
                else:
                    data=r122.get('payload/channel/'+name,r12.get('channel/'+name))
                    if data is None:data=(ROOT/'outputs/crm-r12-channel-reviewed'/name).read_bytes()
                for container,remote in ([(api,'/app/'+name) for api in apis] if group=='backend' else [(gateway,(channel if group=='channel' else '/root/.openclaw/extensions/utide-crm-tools')+'/'+name)]):base[(container,remote)]=data
        for mode in ('preview','apply','failure'):
            with tempfile.TemporaryDirectory() as temp:
                temp=Path(temp);release=temp/'release';release.mkdir()
                for name,data in files.items():
                    target=release/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
                spec=importlib.util.spec_from_file_location('r13_deployer',release/'deploy.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
                runtime=dict(base);events=[]
                def mapped(value):
                    value=str(value)
                    if value=='/root/utide-backups/crm-r12':return temp/'backups'
                    if value.startswith('/root/openclaw-data/workspace/'):
                        dest=temp/'workspaces'/Path(value).name;dest.mkdir(parents=True,exist_ok=True);return dest
                    return Path(value)
                def run(*args,input=None):
                    events.append(args)
                    if args[:3]==('docker','exec',gateway) and 'find' in args:return channel+'/package.json'
                    if args[:2]==('docker','cp'):
                        source,target=args[2:]
                        if any(source.startswith(c+':') for c in [gateway,*apis]):
                            c,path=source.split(':',1);Path(target).write_bytes(runtime[c,path])
                        elif not Path(source).is_dir():
                            c,path=target.split(':',1);runtime[c,path]=Path(source).read_bytes()
                    if args[:2]==('docker','exec') and 'sh' in args:
                        if 'rm -f -- "$1"' in args:
                            runtime.pop((args[2],args[-1]),None);return ''
                        return 'EXISTS' if (args[2],args[-1]) in runtime else 'ABSENT'
                    if 'UTIDE_MAIL_SEND_ENABLED' in ' '.join(args):return '0'
                    if mode=='failure' and input and 'r12-2 deployment probe' in input and apis[1] in args:raise RuntimeError('injected production probe failure')
                    return 'OK'
                import sys
                with patch.object(mod,'run',run),patch.object(mod,'Path',mapped),patch.object(mod.time,'sleep',lambda n:None),patch.object(sys,'argv',['deploy','--release-dir',str(release)]+(['--apply'] if mode!='preview' else [])),redirect_stdout(io.StringIO()),redirect_stderr(io.StringIO()):
                    if mode=='failure':
                        with self.assertRaises(RuntimeError):mod.main()
                    else:mod.main()
                if mode in ('preview','failure'):
                    self.assertEqual(runtime,base,mode)
                if mode=='preview':self.assertFalse(any(e[:2] in [('docker','stop'),('docker','restart')] for e in events))
                if mode=='apply':
                    self.assertNotEqual(runtime,base)
                    for api in apis:self.assertIn(('docker','restart',api),events)
                    self.assertIn(('docker','start',gateway),events)

