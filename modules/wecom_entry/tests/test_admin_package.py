import hashlib
import unittest
from modules.wecom_entry.tools.build_admin_package import payload


class AdminPackageTests(unittest.TestCase):
    def test_decoupling_dependencies_are_shipped_and_copied_together(self):
        files=payload()
        docker=files['Dockerfile.api'].decode()
        for name in ['app/api.py','app/mail/pilot.py','app/mail/store.py',
                     'app/mail/batch.py','app/mail/batch_xlsx.py','app/mail/batch_preview.py',
                     'tests/test_mail_standalone.py','tests/test_mail_user_limit.py']:
            self.assertIn(name,files)
            self.assertIn(f'COPY {name} /app/{name}',docker)
        for line in files['SHA256SUMS'].decode().splitlines():
            digest,name=line.split('  ',1)
            self.assertEqual(hashlib.sha256(files[name]).hexdigest(),digest)
        self.assertIn(b'revision=admin-mail-users-r2',files['RELEASE.txt'])


if __name__=='__main__': unittest.main()
