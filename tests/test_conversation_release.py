import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from scripts.build_mail_conversation import payload,ROOT
from scripts.build_mail_html_browserless_release import archive_files

class ConversationReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.files=payload()
    def test_checksums_and_plugin_dependency_closure(self):
        for line in self.files['SHA256SUMS'].decode().splitlines():
            checksum,name=line.split('  ',1)
            self.assertEqual(hashlib.sha256(self.files[name]).hexdigest(),checksum)
        with tarfile.open(fileobj=io.BytesIO(self.files['utide-crm-tools-0.1.11.tgz'])) as archive:
            names=set(archive.getnames())
            for name in ('conversation.mjs','conversation.d.mts','save-grant.mjs','bridge-routing.mjs','turn-guard.mjs','dist/index.js'):
                self.assertIn('package/'+name,names)
            self.assertEqual(json.loads(archive.extractfile('package/package.json').read())['version'],'0.1.11')
    def test_backend_preflight_unknown_source_changes_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);bundle=root/'bundle';bundle.mkdir();app=root/'application';(app/'app/mail').mkdir(parents=True)
            for name,data in self.files.items():
                if name.startswith('app/') or name in ('apply_backend.py','backend-manifest.json'):
                    target=bundle/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
            target=app/'app/mail/batch.py';target.write_bytes(b'custom deployment')
            result=subprocess.run([sys.executable,str(bundle/'apply_backend.py'),'--root',str(app),'--image-build'],capture_output=True)
            self.assertNotEqual(result.returncode,0)
            self.assertEqual(target.read_bytes(),b'custom deployment')
            self.assertFalse((app/'app/mail/quality.py').exists())
    def test_workspace_preserves_surrounding_rules_and_repeats_safely(self):
        from scripts import install_mail_conversation_workspace as installer
        baseline=archive_files(ROOT/'dist/utide-mail-release-20261026-v5-r4.tar.gz')
        with tempfile.TemporaryDirectory() as folder:
            bundle=Path(folder)/'bundle';workspace=Path(folder)/'workspace';bundle.mkdir();workspace.mkdir()
            for name,data in self.files.items():
                if name=='workspace-manifest.json' or name.startswith(('modules/','openclaw-handoff/')):
                    target=bundle/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
            fragment=baseline['modules/wecom_entry/runtime/AGENTS.fragment.md']
            (workspace/'AGENTS.md').write_bytes(b'private user rules\n'+fragment+b'\nkeep this tail')
            source='openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/sales-workflow.md'
            target=workspace/'skills/utide-first-contact-email/references/sales-workflow.md'
            target.parent.mkdir(parents=True);target.write_bytes(baseline[source])
            with patch.object(installer,'ROOT',bundle):
                plan=installer.build_plan(workspace)
                for name,data in plan.items():(workspace/name).write_bytes(data)
                self.assertEqual(installer.build_plan(workspace),{})
            text=(workspace/'AGENTS.md').read_bytes()
            self.assertTrue(text.startswith(b'private user rules\n'));self.assertTrue(text.endswith(b'\nkeep this tail'))
