"""Release checks run in the main repository; not included in the server package."""
import hashlib
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

from scripts.build_intelligence_package import build, release_files, RELEASE


class ReleaseTests(unittest.TestCase):
    def test_allowlist_and_manifest(self):
        files = release_files()
        self.assertTrue({'README.md', 'VALIDATION.md', 'compose.yaml', 'Dockerfile',
                         'sql/001_intelligence_tables.sql', 'sql/002_runtime.sql'} <= set(files))
        for path in files:
            self.assertNotIn('__pycache__', path)
            self.assertNotEqual(Path(path).name, '.env')
            self.assertFalse(path.startswith(('app/agent/', 'app/mail', 'utide-crm-tools/')))
        self.assertNotIn('app/sync_engine.py', files)
        manifest = json.loads(files['MANIFEST.json'])
        self.assertEqual(set(manifest), set(files) - {'MANIFEST.json'})
        self.assertTrue(all(hashlib.sha256(files[name]).hexdigest() == digest
                            for name, digest in manifest.items()))
        mapping = json.loads(files['field-mappings.json'])
        self.assertEqual(set(mapping), {'lead_signals'})
        self.assertEqual(mapping['lead_signals']['market_intelligence_code']['id'], 'f3TNvT')
        self.assertNotIn('UPDATE-', ''.join(files))
        self.assertNotIn('REQUIRED_', files['field-mappings.json'].decode())

    def test_extract_and_run_without_parent_project(self):
        with tempfile.TemporaryDirectory() as directory:
            path, _, digest = build(Path(directory) / 'package.tar.gz')
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
            with tarfile.open(path) as archive:
                self.assertTrue(all(m.isfile() and m.name.startswith(RELEASE + '/') for m in archive.getmembers()))
                archive.extractall(Path(directory) / 'unpacked', filter='data')
            root = Path(directory) / 'unpacked' / RELEASE
            env = dict(os.environ, PYTHON_DOTENV_DISABLED='1')
            env.pop('PYTHONPATH', None)
            env.pop('INTELLIGENCE_TEST_DSN', None)
            for args in [
                ['-m', 'app.intelligence.runtime', '--help'],
                ['-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_intelligence_package*.py', '-v'],
            ]:
                result = subprocess.run([sys.executable, *args], cwd=root, env=env,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
