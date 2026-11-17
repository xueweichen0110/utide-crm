import hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
from scripts.build_crm_r13 import payload,ROOT
from scripts.build_mail_html_browserless_release import archive_files

class R13PackageTests(unittest.TestCase):
    def test_checksum_preflight_preserves_unrelated_code_and_repeat_apply_empty(self):
        files=payload()
        for line in files['SHA256SUMS'].decode().splitlines():
            expected,name=line.split('  ',1);self.assertEqual(hashlib.sha256(files[name]).hexdigest(),expected,name)
        r12=archive_files(ROOT/'outputs/utide-crm-unified-20261103-r12-1.tar.gz')
        r122=archive_files(ROOT/'outputs/utide-crm-batch-card-20261103-r12-2.tar.gz')
        old=archive_files(ROOT/'outputs/utide-unified-20261031-r10-1.tar.gz')
        with tempfile.TemporaryDirectory() as temp:
            release=Path(temp)/'release';stage=Path(temp)/'stage';release.mkdir();stage.mkdir()
            for name,data in files.items():
                path=release/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
            spec=importlib.util.spec_from_file_location('prepare_r13',release/'prepare.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            manifests=json.loads(files['MANIFEST.json'])
            for group,entries in manifests.items():
                target=stage/group;target.mkdir()
                for name,item in entries.items():
                    if item.get('allow_create'):continue
                    if item.get('mode')=='functions':
                        if name=='app/api.py':data=b'from fastapi import FastAPI,Request\napp=FastAPI()\ndef untouched():\n return 123\n'
                        else:data=old[name]+b'\ndef untouched():\n return 123\n'
                    elif group=='backend':data=r122.get('payload/backend/'+name,old.get(name))
                    elif group=='channel':
                        data=r122.get('payload/channel/'+name,r12.get('channel/'+name))
                        if data is None:data=(ROOT/'outputs/crm-r12-channel-reviewed'/name).read_bytes()
                    else:
                        data=r122.get('payload/tools/'+name)
                        if data is None:
                            import io,tarfile
                            with tarfile.open(fileobj=io.BytesIO(r12['utide-crm-tools-0.1.17.tgz'])) as archive:data=archive.extractfile('package/'+name).read()
                    path=target/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
                changes=module.plan(target,group)
                for name,data in changes.items():
                    path=target/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
                self.assertEqual(module.plan(target,group),{},group)
                if group=='backend':
                    self.assertIn(b'def untouched()', (target/'app/api.py').read_bytes())
                    self.assertIn(b'def untouched()', (target/'app/sync_engine.py').read_bytes())
            self.assertIn(b'utide_crm_identity_review',files['payload/tools/dist/index.js'])
