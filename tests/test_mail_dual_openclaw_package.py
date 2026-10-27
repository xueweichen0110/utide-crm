import hashlib
import io
import json
import tarfile
import unittest
from scripts.build_mail_dual_openclaw_package import payload


class DualPackage(unittest.TestCase):
    def test_plugin_and_upload_use_the_same_routing_source_and_package_versions_match(self):
        files=payload()
        for line in files['SHA256SUMS'].decode().splitlines():
            digest,name=line.split('  ',1)
            self.assertEqual(hashlib.sha256(files[name]).hexdigest(),digest)
        version=json.loads(files['RELEASE.json'])['plugin_version']
        with tarfile.open(fileobj=io.BytesIO(files[f'plugin/openclaw-plugin-utide-crm-tools-{version}.tgz'])) as archive:
            self.assertEqual(archive.extractfile('package/bridge-routing.mjs').read(),files['utide-crm-tools/bridge-routing.mjs'])
            manifest=json.load(archive.extractfile('package/openclaw.plugin.json'))
            self.assertEqual(manifest['version'],version)
            self.assertIn('package/save-grant.mjs',archive.getnames())
            self.assertIn('accountRoutes',manifest['configSchema']['properties'])
            self.assertIn(b'../bridge-routing.mjs',archive.extractfile('package/dist/index.js').read())
        self.assertEqual(len(files),9)
        self.assertFalse(any('.private' in name or name.endswith('.env') for name in files))


if __name__=='__main__':unittest.main()
