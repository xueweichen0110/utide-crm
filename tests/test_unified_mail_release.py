import hashlib
import io
import json
import tarfile
import unittest


class UnifiedReleaseTests(unittest.TestCase):
    def test_release_is_buildable_complete_and_excludes_secrets(self):
        from scripts.build_unified_mail_package import payload
        files=payload()
        for path in ('README.md','dev/Dockerfile','requirements.txt','package-lock.json','app/mail/batch.py',
                     'app/leads/service.py','sql/018_sales_leads.sql','sql/019_mail_batches.sql',
                     'scripts/migrate_mail_batches.py','compose.mail-production.yml','.env.mail-production.example',
                     'docs/mail-production-rollout.md','materials/mail-batch/邮件名单模板.xlsx'):
            self.assertIn(path,files)
        for path in files:
            self.assertNotIn('.private/',path)
            self.assertNotIn('node_modules/',path)
            self.assertNotIn('__pycache__/',path)
            if path.split('/')[-1].startswith('.env'): self.assertTrue(path.endswith('.example'))
        for line in files['SHA256SUMS'].decode().splitlines():
            digest,name=line.split('  ',1)
            self.assertEqual(hashlib.sha256(files[name]).hexdigest(),digest)
        info=json.loads(files['RELEASE.json'])
        self.assertEqual(info['plugin_version'],'0.1.3')
        self.assertFalse(info['production_ready'])
        with tarfile.open(fileobj=io.BytesIO(files['plugin/openclaw-plugin-utide-crm-tools-0.1.3.tgz'])) as archive:
            self.assertIn('package/dist/index.js',archive.getnames())
