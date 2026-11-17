import unittest
from unittest.mock import patch
from tests import test_mail_auto_save as auto_tests
from app.mail.pilot import DraftConflict

class DraftPresenceTests(unittest.TestCase):
    setUp=auto_tests.AutoSaveDraftTests.setUp
    def saved(self):
        result=self.pilot.save_reviewed(self.p,dict(self.draft))
        self.box.source=self.box.appended[0]
        return result
    def test_reused_draft_is_verified_in_mailbox(self):
        self.saved()
        result=self.pilot.save_reviewed(self.p,dict(self.draft))
        self.assertTrue(result['mailbox_verified'])
        self.assertEqual(len(self.box.appended),1)
    def test_deleted_draft_is_not_reported_as_present_and_not_recreated(self):
        self.saved()
        with patch.object(self.pilot,'live_snapshot',side_effect=DraftConflict('draft_not_found','not found',0)):
            result=self.pilot.save_reviewed(self.p,dict(self.draft))
        self.assertEqual(result['error_code'],'draft_not_found')
        self.assertNotEqual(result['state'],'draft_created')
        self.assertFalse(result['mailbox_verified'])
        self.assertEqual(len(self.box.appended),1)
        self.assertEqual(len(self.store.actions),1)
    def test_ambiguous_or_disconnected_draft_is_not_a_saved_success(self):
        self.saved()
        for error in (DraftConflict('draft_ambiguous','ambiguous',2),TimeoutError('secret')):
            with patch.object(self.pilot,'live_snapshot',side_effect=error):
                result=self.pilot.save_reviewed(self.p,dict(self.draft))
            self.assertEqual(result['type'],'error')
            self.assertFalse(result['mailbox_verified'])
            self.assertNotIn('secret',str(result))
        self.assertEqual(len(self.box.appended),1)
    def test_confirmation_and_batch_reentry_verify_existing_draft(self):
        self.saved();row=next(iter(self.store.actions.values()))
        with patch.object(self.pilot,'live_snapshot',side_effect=DraftConflict('draft_not_found','not found',0)):
            for result in (self.pilot.propose(self.p,'a@example.test',dict(self.draft)),
                           self.pilot.execute_reviewed_action(self.p,'a@example.test',dict(row))):
                self.assertEqual(result['error_code'],'draft_not_found')
                self.assertFalse(result['mailbox_verified'])
