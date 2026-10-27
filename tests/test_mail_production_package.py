import hashlib
import unittest
from scripts.build_mail_production_apply_package import payload,REHEARSED


class ProductionPackageTests(unittest.TestCase):
    def test_exact_rehearsed_sql_and_target_guard(self):
        files=payload()
        self.assertEqual(hashlib.sha256(files['sql/020_mail_production_upgrade.sql']).hexdigest(),REHEARSED)
        text=files['production-apply.sql'].decode()
        self.assertEqual(text.count("IF current_database() <> 'utide_crm' THEN"),1)
        self.assertTrue(text.startswith('\\set ON_ERROR_STOP on\nBEGIN;'))
        self.assertTrue(text.endswith('COMMIT;\n'))
        self.assertNotIn('DROP CONSTRAINT',text)
        self.assertNotIn('INSERT INTO agent_users',text)
        for line in files['SHA256SUMS'].decode().splitlines():
            digest,name=line.split('  ',1)
            self.assertEqual(hashlib.sha256(files[name]).hexdigest(),digest)
