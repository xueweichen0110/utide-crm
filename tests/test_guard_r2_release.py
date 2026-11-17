"""Synthetic release checks: no Docker, mailbox or database required."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from scripts import guard_r2_apply as apply
from scripts import guard_r2_switch as switch


class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.root=self.base/'app';self.root.mkdir()
        self.package=self.base/'package';self.package.mkdir()
        self.old=b'x=1\n';self.new=b'x=2\n'
        (self.root/'first.py').write_bytes(self.old)
        self.files={}
        for name,old in [('first.py',self.old),('second.py',None)]:
            p=self.package/'payload/baseline'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(self.new)
            self.files[name]={'before':apply.digest(old) if old else None,'after':apply.digest(self.new),'allow_create':old is None}
        self.write_manifest()

    def write_manifest(self):
        (self.package/'MANIFEST.json').write_text(json.dumps({'phases':{'baseline':self.files}}))

    def test_restore_and_idempotence(self):
        changes=apply.plan(self.root,self.package,'baseline');self.assertEqual(len(changes),2)
        for p,data in changes.items():p.write_bytes(data)
        self.assertEqual(apply.plan(self.root,self.package,'baseline'),{})

    def test_unknown_existing_addition_rejects_without_writing_first_file(self):
        (self.root/'second.py').write_text('unrelated=True\n')
        with self.assertRaisesRegex(ValueError,'Unknown'):apply.plan(self.root,self.package,'baseline')
        self.assertEqual((self.root/'first.py').read_bytes(),self.old)

    def test_tampered_payload_rejects_without_mutation(self):
        (self.package/'payload/baseline/second.py').write_text('x=9\n')
        with self.assertRaisesRegex(ValueError,'Payload mismatch'):apply.plan(self.root,self.package,'baseline')
        self.assertEqual((self.root/'first.py').read_bytes(),self.old)

    def test_missing_prerequisite_rejected(self):
        (self.root/'first.py').unlink()
        with self.assertRaises(ValueError):apply.plan(self.root,self.package,'baseline')

    def test_path_traversal_rejected(self):
        self.files['../escape.py']=self.files['first.py'];self.write_manifest()
        with self.assertRaisesRegex(ValueError,'Unsafe'):apply.plan(self.root,self.package,'baseline')


class SwitchTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.directory=self.root/'stack';self.directory.mkdir()
        self.config=self.directory/'compose.v5-r1.images.json'
        self.original=json.dumps({'services':{'api':{'image':'old'},'mail-idle':{'image':'keep'}}}).encode()
        self.config.write_bytes(self.original)
        self.manifest={'base_image_id':'base','live_hashes':{'app/a.py':'live'},'phases':{'guard':{'app/a.py':{'after':'new'}}}}
        (self.root/'MANIFEST.json').write_text(json.dumps(self.manifest))
        labels={'com.docker.compose.project':'utide-mail-test','com.docker.compose.project.config_files':','.join(str(self.directory/n) for n in ['compose.managed.json','compose.v5-r1.images.json'])}
        self.live={'Image':'base','Config':{'Labels':labels}}
        self.current={'app/a.py':'live'};self.candidate={'app/a.py':'new'};self.recovery={'app/a.py':'live'}

    def inspect(self,kind,name):
        if kind=='container':return self.live
        return {'Id':{'old':'base',switch.TARGET:'candidate',switch.ROLLBACK:'recovery'}[name]}

    def invoke(self,apply_flag=False):
        real_path=Path
        def path(value):
            return self.root/'backups' if str(value)=='/root/utide-mail-backups' else real_path(value)
        with patch.object(switch,'__file__',str(self.root/'switch_test.py')),patch.object(switch,'DIRECTORY',self.directory),patch.object(switch,'Path',side_effect=path),patch.object(switch,'inspect',side_effect=self.inspect),patch.object(switch,'hashes',return_value=self.current),patch.object(switch,'image_hashes',side_effect=lambda image,names:self.candidate if image=='candidate' else self.recovery),patch('sys.argv',['switch_test.py']+(['--apply'] if apply_flag else [])),redirect_stdout(io.StringIO()):
            switch.main()

    def test_preview_does_not_write(self):
        self.invoke();self.assertEqual(self.config.read_bytes(),self.original)

    def test_changed_live_source_rejected(self):
        self.current={'app/a.py':'changed'}
        with self.assertRaisesRegex(ValueError,'Running source changed'):self.invoke()
        self.assertEqual(self.config.read_bytes(),self.original)

    def test_incomplete_rollback_rejected(self):
        self.recovery={}
        with self.assertRaisesRegex(ValueError,'Rollback'):self.invoke()

    def test_incorrect_candidate_rejected(self):
        self.candidate={}
        with self.assertRaisesRegex(ValueError,'Candidate'):self.invoke()

    def test_apply_only_api_and_back_up_hotfix_rollback(self):
        self.invoke(True)
        config=json.loads(self.config.read_bytes())
        self.assertEqual(config['services']['api']['image'],switch.TARGET)
        self.assertEqual(config['services']['mail-idle']['image'],'keep')
        backup=next((self.root/'backups').iterdir())
        self.assertEqual((backup/'original.images.json').read_bytes(),self.original)
        self.assertEqual(json.loads((backup/'rollback.images.json').read_text())['services']['api']['image'],switch.ROLLBACK)
