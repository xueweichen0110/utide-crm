import unittest
from pathlib import Path
import tempfile
from scripts.build_development_source_zip import collect,permitted


class DevelopmentSourceZipTests(unittest.TestCase):
    def test_live_state_and_private_files_are_excluded(self):
        for name in ('deploy/.env','app/.env.production','app/.private/key.py',
            'docs/.obsidian/settings.json','utide-crm-tools/node_modules/a/index.js',
            'app/__pycache__/x.py','deploy/private.backup','materials/client.xlsx'):
            self.assertFalse(permitted(Path(name)),name)
        for name in ('deploy/.env.example','app/mail/pilot.py',
            'modules/wecom_entry/runtime/entry.mjs','materials/mail-batch/邮件名单模板.xlsx'):
            self.assertTrue(permitted(Path(name)),name)

    def test_collect_ignores_root_secrets_and_historical_archives(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name in ('app/mail/pilot.py','app/.private/secret.py',
                '.env.mail-production','.env.example','dist/old.tar.gz','README.md'):
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'test')
            self.assertEqual(set(collect(root)),{'app/mail/pilot.py','.env.example','README.md'})
