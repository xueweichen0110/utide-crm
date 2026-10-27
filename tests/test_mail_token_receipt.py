"""Root-cause evidence for failed confirmations: redaction vs real submitted value."""
import hashlib
import json
import logging
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app.access_control import Principal
from app.mail.pilot import PilotService
from fastapi import HTTPException
from tests.test_mail_pilot import FakeStore, FakeMailbox, CONFIG


class TokenReceiptTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict('os.environ', {'UTIDE_MAIL_ACCOUNTS_JSON': CONFIG, 'UTIDE_MAIL_PILOT_USERS': 'pilot-a,pilot-b'})
        env.start(); self.addCleanup(env.stop)
        self.p = Principal('pilot-a', None, 'A', frozenset({('mail:a@example.test', 'read_own'), ('mail:a@example.test', 'write_own')}))
        self.store = FakeStore(); self.box = FakeMailbox()
        self.pilot = PilotService(self.store, lambda uid: self.p, lambda uid: (self.box, 'Drafts'), lambda uid: '')

    def issue(self):
        result = self.pilot.handle(self.p, {'action': 'draft', 'subject': 'S', 'body': 'B', 'to': 'client@example.test'})
        self.assertEqual(result['type'], 'confirmation')
        return result['confirmation_token']

    def test_token_value_class_separates_placeholder_from_real_token(self):
        self.assertEqual(PilotService.token_value_class('***'), 'redacted_placeholder')
        self.assertEqual(PilotService.token_value_class('[TOKEN]'), 'redacted_placeholder')
        self.assertEqual(PilotService.token_value_class(''), 'empty_or_placeholder')
        self.assertEqual(PilotService.token_value_class('abcdefghijkl'), 'unknown_prefix')
        self.assertEqual(PilotService.token_value_class('mp.' + 'x' * 40), 'shaped_token')

    def test_unknown_token_is_diagnosed_without_deleting_or_retrying(self):
        pending = self.issue()
        before = dict(self.store.actions[hashlib.sha256(pending.encode()).hexdigest()])
        with self.assertLogs('utide.mail.confirm', level='WARNING') as logs:
            with self.assertRaises(HTTPException):
                self.pilot.confirm(self.p, '***')
        line = logs.output[0]
        record = json.loads(line.split('utide.mail.confirm:', 1)[-1])
        self.assertEqual(record['token_value_class'], 'redacted_placeholder')
        self.assertEqual(record['token_length'], 3)
        self.assertNotIn('***', line)
        self.assertFalse(record['details']['hash_matches_any_row'])
        # Pending rows are preserved: no cancel, no delete, no retry.
        after = self.store.actions[hashlib.sha256(pending.encode()).hexdigest()]
        self.assertEqual(after['state'], before['state'])
        self.assertEqual(self.store.receipt_diagnostics(self.p, 'a@example.test', 'x')['live_pending_rows'], 1)

    def test_real_token_still_confirms_and_diagnostic_expiry_state_is_reported(self):
        token = self.issue()
        result = self.pilot.confirm(self.p, token)
        self.assertEqual(result['state'], 'draft_created')
        digest = hashlib.sha256(token.encode()).hexdigest()
        self.assertTrue(self.store.receipt_diagnostics(self.p, 'a@example.test', digest)['hash_matches_own_mailbox'])

    def test_expired_pending_row_is_reported_as_expired_not_as_wrong_token(self):
        token = self.issue()
        row = self.store.actions[hashlib.sha256(token.encode()).hexdigest()]
        row['expires_at'] = datetime.now(timezone.utc) - timedelta(minutes=1)
        with self.assertRaises(ValueError):
            self.pilot.confirm(self.p, token)
        self.assertTrue(self.store.receipt_diagnostics(self.p, 'a@example.test', hashlib.sha256(token.encode()).hexdigest())['matched_expired'])


if __name__ == '__main__':
    unittest.main()
