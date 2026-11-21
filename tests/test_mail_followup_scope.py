import unittest
from unittest.mock import MagicMock,patch
from app.mail.followup_scope import in_followup_scope,is_actual_sent


class ScopeTests(unittest.TestCase):
    def test_sent_requires_event_and_timestamp(self):
        self.assertTrue(is_actual_sent({'direction':'outbound','event_kind':'sent','sent_at':'evidence'}))
        self.assertFalse(is_actual_sent({'direction':'outbound','event_kind':'draft_created','sent_at':'evidence'}))
        self.assertFalse(is_actual_sent({'direction':'outbound','event_kind':'sent'}))

    def test_unanchored_inbound_not_displayed(self):
        cur=MagicMock()
        self.assertFalse(in_followup_scope(cur,{'direction':'inbound'},'a','a@example.com'))
        cur.execute.assert_not_called()

    def test_received_mail_can_enter_without_thread_reference(self):
        cur=MagicMock()
        self.assertTrue(in_followup_scope(
            cur, {'direction':'inbound','received_at':'evidence'}, 'a','a@example.com'))
        cur.execute.assert_not_called()
