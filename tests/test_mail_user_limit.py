"""Configurable mailbox allowlist capacity; no database or network."""
import unittest
from unittest.mock import patch
from app.mail.pilot import pilot_users


class MailUserLimitTests(unittest.TestCase):
    def users(self, limit=None, users='one,two,three', accounts=None):
        env={'UTIDE_MAIL_PILOT_USERS':users}
        if limit is not None: env['UTIDE_MAIL_MAX_USERS']=limit
        with patch.dict('os.environ',env,clear=True), patch('app.mail.pilot.account_configs',return_value=accounts or dict.fromkeys(['one','two','three'])):
            return pilot_users()

    def test_default_preserves_two_user_limit(self):
        self.assertEqual(self.users(users='one,two'),['one','two'])
        with self.assertRaises(ValueError): self.users()

    def test_three_users_can_be_explicitly_enabled(self):
        self.assertEqual(self.users('3'),['one','two','three'])
        self.assertEqual(self.users('3',users=''),[])

    def test_invalid_capacity_fails_closed(self):
        for limit in ['0','-1','','abc','2.5']:
            with self.subTest(limit=limit),self.assertRaises(ValueError): self.users(limit)

    def test_over_capacity_duplicate_and_unmapped_users_still_rejected(self):
        for limit,users in [('2','one,two,three'),('3','one,one'),('3','one,unknown')]:
            with self.subTest(users=users),self.assertRaises(ValueError): self.users(limit,users)


if __name__=='__main__': unittest.main()
