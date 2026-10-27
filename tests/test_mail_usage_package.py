"""Frozen baseline, package integrity and progressive Skill installer contracts."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.build_mail_usage_compact import ROOT, SKILL_ROOT, baseline, digest, payload


class UsagePackageTests(unittest.TestCase):
    def setUp(self):
        staging=ROOT/'.private/usage-package-tests'
        staging.mkdir(parents=True,exist_ok=True)
        temp=tempfile.TemporaryDirectory(dir=staging)
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.package=self.root/'package'
        self.app=self.root/'app';self.runtime=self.root/'runtime';self.runtime.mkdir()
        self.files=payload();self.old=baseline()
        for name,data in self.files.items():
            path=self.package/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
        self.manifest=json.loads(self.files['backend-manifest.json'])
        for name in self.manifest:
            path=self.app/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(self.old[name])

    def apply(self):
        return subprocess.run([sys.executable,str(self.package/'apply_backend.py'),'--root',str(self.app),
            '--runtime-root',str(self.runtime)],capture_output=True,timeout=15)

    def test_install_is_idempotent_and_preserves_draft_fix(self):
        pilot=(self.app/'app/mail/pilot.py').read_bytes()
        for _ in range(2):
            result=self.apply()
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertEqual((self.app/'app/mail/pilot.py').read_bytes(),pilot)
        for name,m in self.manifest.items():self.assertEqual(digest((self.app/name).read_bytes()),m['after'])
        self.assertTrue((self.runtime/'tests/test_mail_generation_usage.py').is_file())

    def test_unknown_baseline_and_corrupt_payload_stop_before_any_write(self):
        target=self.app/'app/mail/batch.py';before=target.read_bytes()
        (self.app/'app/api.py').write_bytes(b'# unknown custom version')
        self.assertNotEqual(self.apply().returncode,0)
        self.assertEqual(target.read_bytes(),before)
        (self.app/'app/api.py').write_bytes(self.old['app/api.py'])
        (self.package/'app/mail/batch.py').write_bytes(b'# corrupt')
        self.assertNotEqual(self.apply().returncode,0)
        self.assertEqual(target.read_bytes(),before)

    def workspace(self):
        workspace=self.root/'workspace'
        for skill in ('utide-first-contact-email','utide-inquiry-reply','utide-company-research'):
            name='skills/'+skill+'/SKILL.md';target=workspace/name
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(self.old['openclaw-handoff/workspace/wecom-crm/'+name])
        reference=workspace/'skills/utide-first-contact-email/references/products.md'
        reference.parent.mkdir();reference.write_bytes(b'private approved product facts')
        return workspace

    def installer(self,workspace,apply=False):
        command=[sys.executable,'-m','scripts.install_compact_mail_skill','--workspace',str(workspace)]
        if apply:command+=['--apply','--backup-root',str(self.root/'backups')]
        return subprocess.run(command,cwd=self.package,capture_output=True,timeout=15)

    def test_skill_preview_apply_and_repeat_keep_product_reference(self):
        workspace=self.workspace();entry=workspace/'skills/utide-first-contact-email/SKILL.md'
        before=entry.read_bytes()
        result=self.installer(workspace)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(entry.read_bytes(),before)
        for _ in range(2):
            result=self.installer(workspace,True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertLess(len(entry.read_bytes()),len(before)/2)
        self.assertEqual((entry.parent/'references/products.md').read_bytes(),b'private approved product facts')
        self.assertTrue((entry.parent/'references/sales-workflow.md').is_file())

    def test_unknown_sales_reference_blocks_skill_update(self):
        workspace=self.workspace();entry=workspace/'skills/utide-first-contact-email/SKILL.md'
        before=entry.read_bytes()
        (entry.parent/'references/sales-workflow.md').write_bytes(b'custom rules')
        self.assertNotEqual(self.installer(workspace,True).returncode,0)
        self.assertEqual(entry.read_bytes(),before)

    def test_integrity_and_prepare_support_exact_deployed_tag(self):
        for line in self.files['SHA256SUMS'].decode().splitlines():
            expected,name=line.split('  ',1)
            self.assertEqual(hashlib.sha256(self.files[name]).hexdigest(),expected)
        prepare=self.files['scripts/prepare_mail_acceptance_fix.py'].decode()
        compile(prepare,'prepare','exec')
        self.assertIn("choices=('20261026-usage-compact-r1',)",prepare)
        self.assertIn("f'utide-mail-{kind}:20261026-draft-identity-r1-{environment}'",prepare)
