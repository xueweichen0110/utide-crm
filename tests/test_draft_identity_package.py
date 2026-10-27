"""Release installer checks against frozen v3 bytes; no Docker or network."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

from scripts.build_draft_identity_fix import BASE, ROOT, payload


class IdentityPackageTests(unittest.TestCase):
    def setUp(self):
        staging = ROOT/'.private'/'identity-package-tests'
        staging.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=staging)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.package = self.root/'package'
        self.app = self.root/'app'
        self.runtime = self.root/'runtime'
        self.runtime.mkdir()
        for name, data in payload().items():
            path = self.package/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.manifest = json.loads((self.package/'backend-manifest.json').read_text())
        with tarfile.open(ROOT/'dist'/(BASE+'.tar.gz')) as archive:
            for name in self.manifest:
                path = self.app/name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(archive.extractfile(BASE+'/'+name).read())

    def apply(self):
        return subprocess.run([sys.executable, str(self.package/'apply_backend.py'),
            '--root', str(self.app), '--runtime-root', str(self.runtime)], capture_output=True, timeout=15)

    def test_baseline_update_is_idempotent_and_preserves_guards(self):
        for _ in range(2):
            result = self.apply()
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for name, entry in self.manifest.items():
            self.assertEqual(hashlib.sha256((self.app/name).read_bytes()).hexdigest(), entry['after'])
        self.assertTrue((self.runtime/'tests/test_mail_draft_identity.py').is_file())

    def test_unknown_api_blocks_all_writes(self):
        pilot = self.app/'app/mail/pilot.py'
        before = pilot.read_bytes()
        (self.app/'app/api.py').write_bytes(b'# unknown customization')
        self.assertNotEqual(self.apply().returncode, 0)
        self.assertEqual(pilot.read_bytes(), before)
        self.assertFalse((self.runtime/'RUNTIME_TESTS.json').exists())

    def test_corrupted_payload_blocks_all_writes(self):
        pilot = self.app/'app/mail/pilot.py'
        before = pilot.read_bytes()
        (self.package/'app/mail/pilot.py').write_bytes(b'# corrupted')
        self.assertNotEqual(self.apply().returncode, 0)
        self.assertEqual(pilot.read_bytes(), before)

    def test_prepare_supports_current_and_target_images(self):
        source = (self.package/'scripts/prepare_mail_acceptance_fix.py').read_text()
        compile(source, 'prepare', 'exec')
        self.assertIn("choices=('20261026-draft-identity-r1',", source)
        self.assertIn("f'utide-mail-{kind}:20261024-acceptance-v3-{environment}'):", source)
