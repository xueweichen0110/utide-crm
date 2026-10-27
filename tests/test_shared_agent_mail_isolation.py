"""Shared agent, distinct trusted users; synthetic mailboxes only."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.access_control import Principal
from app.mail.accounts import account_configs, authorize_mail, mail_environment
from app.mail.setup import authorized


CONFIG = json.dumps({
    'cxw': {'address': 'cxw@example.test', 'password_env': 'CXW_PASSWORD'},
    'nep': {'address': 'nep@example.test', 'password_env': 'NEP_PASSWORD'},
})


class SharedAgentMailIsolation(unittest.TestCase):
    def test_cxw_cannot_use_legacy_default_mailbox(self):
        with self.assertRaises(ValueError):
            mail_environment('cxw', {'WECOM_MAIL_USERNAME': 'legacy@example.test',
                                     'WECOM_MAIL_APP_PASSWORD': 'legacy-secret'})

    def test_two_users_have_distinct_credentials_and_signatures(self):
        env = {'UTIDE_MAIL_ACCOUNTS_JSON': CONFIG, 'CXW_PASSWORD': 'cxw-secret',
               'NEP_PASSWORD': 'nep-secret', 'WECOM_MAIL_APP_PASSWORD': 'legacy-secret'}
        for actor, other in [('cxw', 'nep'), ('nep', 'cxw')]:
            with self.subTest(actor=actor):
                result = mail_environment(actor, env)
                self.assertEqual(result['WECOM_MAIL_USERNAME'], actor + '@example.test')
                self.assertEqual(result['WECOM_MAIL_APP_PASSWORD'], actor + '-secret')
                self.assertEqual(result['WECOM_MAIL_NAMED_ACCOUNT'], actor)
                self.assertEqual(Path(result['WECOM_MAIL_SIGNATURE_DIR']).name, actor)
                self.assertNotIn(other + '-secret', result.values())
                self.assertNotIn('legacy-secret', result.values())
        self.assertEqual(env['WECOM_MAIL_APP_PASSWORD'], 'legacy-secret')

    def test_cxw_binding_requires_own_mail_grant_even_for_crm_admin(self):
        admin = Principal('cxw', None, 'Admin', frozenset({('crm', 'admin')}))
        with patch.dict('os.environ', {'UTIDE_MAIL_ACCOUNTS_JSON': CONFIG}), \
             patch('app.access_control.load_principal', return_value=admin):
            self.assertIn('cxw', account_configs())
            with self.assertRaises(HTTPException):
                authorized('cxw')
            own = Principal('cxw', None, 'Admin', admin.permissions | {
                ('mail:cxw@example.test', 'read_own'), ('mail:cxw@example.test', 'write_own')})
            with patch('app.access_control.load_principal', return_value=own):
                authorized('cxw')
            for action in ['read', 'write']:
                self.assertEqual(authorize_mail('cxw', action, own), 'cxw@example.test')
                with self.assertRaises(ValueError):
                    authorize_mail('nep', action, own)

    def test_duplicate_mailbox_is_rejected(self):
        duplicate = json.loads(CONFIG)
        duplicate['nep']['address'] = 'CXW@example.test'
        with self.assertRaises(ValueError):
            account_configs({'UTIDE_MAIL_ACCOUNTS_JSON': json.dumps(duplicate)})


if __name__ == '__main__':
    unittest.main()
