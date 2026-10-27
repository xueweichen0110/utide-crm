import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.build_html_draft_fix import ROOT,baseline,payload
from scripts.build_mail_usage_compact import digest


class HtmlDraftPackageTests(unittest.TestCase):
    def setUp(self):
        staging=ROOT/'.private/html-draft-package-tests';staging.mkdir(parents=True,exist_ok=True)
        temp=tempfile.TemporaryDirectory(dir=staging);self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.package=self.root/'package';self.app=self.root/'app'
        self.runtime=self.root/'runtime';self.runtime.mkdir()
        self.old=baseline();self.files=payload()
        for name,data in self.files.items():
            path=self.package/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
        self.manifest=json.loads(self.files['backend-manifest.json'])
        for name in self.manifest:
            if name not in self.old:continue
            path=self.app/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(self.old[name])

    def apply(self):
        return subprocess.run([sys.executable,str(self.package/'apply_backend.py'),'--root',str(self.app),
            '--runtime-root',str(self.runtime)],capture_output=True,timeout=15)

    def test_backend_install_and_repeat_preserve_existing_usage_modules(self):
        metrics=(self.app/'app/mail/batch_generation.py').read_bytes()
        for _ in range(2):
            result=self.apply();self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        for name,entry in self.manifest.items():self.assertEqual(digest((self.app/name).read_bytes()),entry['after'])
        self.assertEqual((self.app/'app/mail/batch_generation.py').read_bytes(),metrics)
        self.assertTrue((self.runtime/'tests/test_draft_recovery.py').is_file())

    def test_unknown_baseline_and_conflicting_new_file_rejected_before_write(self):
        pilot=self.app/'app/mail/pilot.py';before=pilot.read_bytes()
        new=self.app/'app/mail/draft_html.py';new.write_bytes(b'unknown module')
        self.assertNotEqual(self.apply().returncode,0)
        self.assertEqual(pilot.read_bytes(),before)
        self.assertFalse((self.runtime/'RUNTIME_TESTS.json').exists())

    def test_skill_preflight_update_and_repeat_preserve_other_files(self):
        workspace=self.root/'workspace'
        for name in json.loads(self.files['skill-manifest.json']):
            target=workspace/name;target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(self.old['openclaw-handoff/workspace/wecom-crm/'+name])
        product=workspace/'skills/utide-first-contact-email/references/products.md'
        product.parent.mkdir();product.write_bytes(b'untouched')
        args=[sys.executable,'-m','scripts.install_html_mail_skills','--workspace',str(workspace)]
        result=subprocess.run(args,cwd=self.package,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        for _ in range(2):
            result=subprocess.run(args+['--apply','--backup-root',str(self.root/'backups')],cwd=self.package,capture_output=True,timeout=15)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertEqual(product.read_bytes(),b'untouched')

    def test_prepare_keeps_current_usage_compact_baseline(self):
        source=self.files['scripts/prepare_mail_acceptance_fix.py'].decode()
        compile(source,'prepare','exec')
        self.assertIn("choices=('20261026-html-draft-r1',)",source)
        self.assertIn("f'utide-mail-{kind}:20261026-usage-compact-r1-{environment}'",source)
        self.assertIn("f'utide-mail-{kind}:20261026-v5-r4-{environment}'",source)
