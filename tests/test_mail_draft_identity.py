"""Synthetic broad IMAP search results; no network or database."""
import unittest
from unittest.mock import patch

from app.mail.pilot import (DraftConflict, build_message, locate_unchanged_draft,
                            read_draft_snapshot)
from tests import test_mail_pilot as pilot_tests


class DraftIdentityTests(unittest.TestCase):
    def setUp(self):
        self.old = {'id': 'original', 'state': 'draft_created',
                    'mailbox': 'a@example.test',
                    'payload': {'to': '', 'subject': 'Meeting', 'body': 'Monday'},
                    'result': '{"raw_hash":"rewritten"}'}
        self.raw = build_message(self.old['mailbox'], self.old['id'], self.old['payload']).as_bytes()
        self.other = build_message(self.old['mailbox'], 'other', self.old['payload']).as_bytes()

    def mailbox(self, messages):
        from unittest.mock import MagicMock
        box = MagicMock()
        box.capabilities = (b'UIDPLUS',)
        box.select.return_value = ('OK', [b'2'])

        def uid(command, *args):
            if command == 'SEARCH':
                return 'OK', [b' '.join(messages)]
            if command == 'FETCH':
                return 'OK', [(b'metadata', messages[args[0]])]
            raise AssertionError(command)
        box.uid.side_effect = uid
        return box

    def test_read_filters_unrelated_candidates_before_counting(self):
        box = self.mailbox({b'7': self.raw, b'8': self.other})
        self.assertEqual(read_draft_snapshot(box, 'Drafts', self.old)['uid'], '7')

    def test_replace_filters_unrelated_candidates_before_counting(self):
        box = self.mailbox({b'7': self.raw, b'8': self.other})
        self.assertEqual(locate_unchanged_draft(box, 'Drafts', self.old), b'7')

    def test_true_duplicates_still_stop(self):
        for reader in (read_draft_snapshot, locate_unchanged_draft):
            with self.subTest(reader=reader.__name__):
                with self.assertRaises(DraftConflict) as caught:
                    reader(self.mailbox({b'7': self.raw, b'8': self.raw}), 'Drafts', self.old)
                self.assertEqual(caught.exception.code, 'draft_ambiguous')
                self.assertEqual(caught.exception.matching_drafts, 2)

    def test_unreadable_candidate_is_not_silently_ignored(self):
        for reader in (read_draft_snapshot, locate_unchanged_draft):
            with self.subTest(reader=reader.__name__):
                with self.assertRaises(DraftConflict):
                    reader(self.mailbox({b'7': self.raw, b'8': b''}), 'Drafts', self.old)

    def test_no_exact_identity_is_not_found(self):
        for reader in (read_draft_snapshot, locate_unchanged_draft):
            with self.subTest(reader=reader.__name__):
                with self.assertRaises(DraftConflict) as caught:
                    reader(self.mailbox({b'7': self.other}), 'Drafts', self.old)
                self.assertEqual(caught.exception.code, 'draft_not_found')

    def test_too_many_candidates_stop_before_fetch(self):
        box = self.mailbox({str(n).encode(): self.other for n in range(21)})
        with self.assertRaises(DraftConflict) as caught:
            read_draft_snapshot(box, 'Drafts', self.old)
        self.assertEqual(caught.exception.code, 'draft_lookup_limit')
        self.assertEqual(box.uid.call_count, 1)

    def test_duplicate_identity_headers_cannot_pass_content_validation(self):
        raw = b'X-Utide-Draft-ID: original\n' + self.raw
        for reader in (read_draft_snapshot, locate_unchanged_draft):
            with self.subTest(reader=reader.__name__):
                with self.assertRaises(DraftConflict):
                    reader(self.mailbox({b'7': raw}), 'Drafts', self.old)

    def test_post_append_broad_search_does_not_count_new_revision_as_original(self):
        fixture = pilot_tests.PilotWorkflowTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        saved = fixture.service.handle(fixture.a, fixture.request)
        fixture.service.confirm(fixture.a, saved['confirmation_token'])
        fixture.box.source = fixture.box.appended[0]

        def uid(command, *args):
            fixture.box.commands.append((command, args))
            if command == 'SEARCH':
                return 'OK', [b'7 8' if len(fixture.box.appended) == 2 else b'7']
            if command == 'FETCH':
                raw = fixture.box.source if args[0] == b'7' else fixture.box.appended[-1]
                return 'OK', [(b'metadata', raw)]
            return 'OK', [b'done']

        with patch.object(fixture.box, 'uid', side_effect=uid):
            edit = fixture.service.handle(fixture.a, {**fixture.request,
                'body': 'Monday morning', 'edit_id': saved['draft_id']})
            result = fixture.service.confirm(fixture.a, edit['confirmation_token'])
        self.assertEqual(result['state'], 'draft_created')
        self.assertIn(('EXPUNGE', (b'7',)), fixture.box.commands)


if __name__ == '__main__':
    unittest.main()
