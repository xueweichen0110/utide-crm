import unittest
from app.mail.lead_link import choose_link, external_addresses


class LinkRules(unittest.TestCase):
    def test_exact_unique_email(self):
        self.assertEqual(choose_link([{'id':3}], [])['lead_id'],3)

    def test_ambiguous_no_guess(self):
        self.assertEqual(choose_link([{'id':3},{'id':4}], [])['state'],'needs_review')

    def test_thread_email_conflict(self):
        self.assertEqual(choose_link([{'id':3}],[{'id':4}])['state'],'needs_review')

    def test_duplicate_evidence_one_target(self):
        self.assertEqual(choose_link([{'id':3},{'id':3}],[{'id':3}])['lead_id'],3)

    def test_no_evidence_no_name_guess(self):
        self.assertEqual(choose_link([],[])['state'],'unmatched')

    def test_inbound_own_address_excluded(self):
        self.assertEqual(external_addresses({'direction':'inbound','sender_email':'ME@example.com'},'me@example.com'),[])

    def test_inbound_normalized(self):
        self.assertEqual(external_addresses({'direction':'inbound','sender_email':'Alice <A@example.com>'},'me@example.com'),['a@example.com'])
