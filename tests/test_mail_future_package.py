import hashlib
import unittest
from scripts.build_mail_future_package import payload


class FuturePackageTests(unittest.TestCase):
    def test_scope_dependencies_and_admin_scripts_are_in_the_api_image(self):
        files=payload();docker=files['Dockerfile.api'].decode()
        for name in ['app/mail/sync.py','app/mail/sync_control.py','app/mail/store.py','app/mail/setup.py',
                     'scripts/manage_mail_sync.py','scripts/run_mail_idle.py','tests/test_mail_future_sync.py']:
            self.assertIn(name,files)
            self.assertIn(f'COPY {name} /app/{name}',docker)
        self.assertFalse(any(name.endswith('.md') and not name.endswith(('AGENTS.fragment.md','SKILL.md')) for name in files))
        for name in ['scripts/prepare_mail_stack.py','scripts/manage_mail_stack.py',
                     'scripts/patch_wecom_ui.py','modules/wecom_entry/tools/install_mail_skills.py']:
            self.assertIn(name,files)
        for line in files['SHA256SUMS'].decode().splitlines():
            digest,name=line.split('  ',1)
            self.assertEqual(hashlib.sha256(files[name]).hexdigest(),digest)


if __name__=='__main__': unittest.main()
