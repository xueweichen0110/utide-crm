import json
import os
import unittest
from unittest.mock import patch
from app.mail.draft_merge import issue_revision, verify_revision


class RevisionDiagnosticsTests(unittest.TestCase):
    def test_issue_verify_and_rejection_are_correlated_without_secrets(self):
        with patch.dict(os.environ, UTIDE_DRAFT_DIAGNOSTICS='1'), patch('app.mail.draft_merge.bridge_key', return_value=b'test-key'), self.assertLogs('utide.mail.edit_diag', level='WARNING') as logs:
            token = issue_revision('private-actor', 'private-draft', '1', 'digest', {'session': 'private-session'}, now=1000)
            verify_revision(token, 'private-actor', 'private-draft', {'session': 'private-session'}, now=1001)
            with self.assertRaises(ValueError):
                verify_revision(token, 'private-actor', 'private-draft', {'session': 'other'}, now=1001)
            with self.assertRaises(ValueError):
                verify_revision(token[:20], 'private-actor', 'private-draft', now=1001)
        events = [json.loads(line.split('draft_edit_diagnostic ', 1)[1]) for line in logs.output]
        self.assertEqual(events[0]['token_tag'], events[1]['token_tag'])
        self.assertEqual(events[2]['reason'], 'session_binding')
        self.assertEqual(events[3]['reason'], 'token_structure')
        for private in (token, 'private-actor', 'private-draft', 'private-session', 'test-key'):
            self.assertNotIn(private, '\n'.join(logs.output))

    def test_html_rejection_is_named_without_body(self):
        from app.mail.draft_html import update_html
        with patch.dict(os.environ, UTIDE_DRAFT_DIAGNOSTICS='1'), self.assertLogs('utide.mail.edit_diag', level='WARNING') as logs:
            with self.assertRaises(ValueError):
                update_html('<div>secret HTML</div>', 'secret plain', 'new secret')
        self.assertIn('Plain and HTML content differ', logs.output[0])
        self.assertNotIn('secret', logs.output[0])

    def test_expired_and_signature_errors_remain_rejected(self):
        with patch.dict(os.environ, UTIDE_DRAFT_DIAGNOSTICS='1'), patch('app.mail.draft_merge.bridge_key', return_value=b'test-key'):
            token=issue_revision('actor','draft','1','digest',now=1000)
            for submitted,now,reason in ((token,1600,'expiry_window'),
                                         (token[:-1]+('A' if token[-1]!='A' else 'B'),1001,'signature_or_version')):
                with self.subTest(reason=reason), self.assertLogs('utide.mail.edit_diag',level='WARNING') as logs:
                    with self.assertRaises(ValueError):verify_revision(submitted,'actor','draft',now=now)
                self.assertIn(reason,logs.output[0])

    def test_diagnostics_disabled_by_default(self):
        with patch.dict(os.environ, UTIDE_DRAFT_DIAGNOSTICS='0'), patch('app.mail.draft_merge.bridge_key',return_value=b'test-key'), patch('app.mail.draft_merge.logging.getLogger') as log:
            token=issue_revision('actor','draft','1','digest',now=1000)
            verify_revision(token,'actor','draft',now=1001)
            log.assert_not_called()
