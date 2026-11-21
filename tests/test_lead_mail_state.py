import unittest
from datetime import datetime, timezone

from app.mail.lead_mail_state import reply_anchor, unique_contact


class LeadMailStateTests(unittest.TestCase):
    def setUp(self):
        self.mailbox = 'sales@example.test'
        self.sent_time = datetime(2026, 11, 11, tzinfo=timezone.utc)
        self.reply_time = datetime(2026, 11, 12, tzinfo=timezone.utc)
        self.sent = {'id': 919, 'sent_at': self.sent_time, 'lead_id': 609,
                     'recipient_emails': ['sherif@example.org']}
        self.reply = {'id': 920, 'direction': 'inbound', 'event_kind': 'reply_unreviewed',
                      'received_at': self.reply_time, 'sender_email': 'SHERIF@example.org',
                      'refs': ['sent-id']}

    def test_reply_requires_exact_reference_recipient_time_and_business_event(self):
        anchors = {'sent-id': [self.sent]}
        self.assertEqual(reply_anchor(self.reply, anchors, self.mailbox), self.sent)
        for change in ({'refs': ['other-id']}, {'sender_email': 'other@example.org'},
                       {'received_at': datetime(2026, 11, 10, tzinfo=timezone.utc)},
                       {'event_kind': 'auto_reply'},
                       {'raw_data': {'mail_classification': 'promotion'}}):
            with self.subTest(change=change):
                self.assertIsNone(reply_anchor({**self.reply, **change}, anchors, self.mailbox))

    def test_reply_cannot_inherit_conflicting_leads(self):
        reply = {**self.reply, 'refs': ['sent-id', 'other-id']}
        other = {**self.sent, 'id': 915, 'lead_id': 607}
        self.assertIsNone(reply_anchor(reply, {'sent-id': [self.sent], 'other-id': [other]}, self.mailbox))

    def test_exact_contact_chooses_stable_id_and_rejects_ambiguity(self):
        key = (609, 'sherif@example.org')
        self.assertEqual(unique_contact({key: {None, 'contact'}}), (*key, 'contact'))
        self.assertIsNone(unique_contact({key: {'one', 'two'}}))
        self.assertIsNone(unique_contact({key: {'one'}, (607, key[1]): {'one'}}))
