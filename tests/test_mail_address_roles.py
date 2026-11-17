import unittest
from datetime import datetime,timezone
from app.mail.sync import parse_message


class AddressRolesTests(unittest.TestCase):
    def test_to_and_cc_are_separate_without_changing_legacy_recipient_matching(self):
        raw=b'From: sender@example.test\r\nTo: to@example.test\r\nCc: cc@example.test, TO@example.test\r\nSubject: Peptide quotation\r\n\r\nPlease quote peptide supply.'
        row=parse_message(raw,datetime.now(timezone.utc))
        self.assertEqual(row['to_emails'],['to@example.test'])
        self.assertEqual(row['cc_emails'],['cc@example.test','to@example.test'])
        self.assertEqual(row['recipients'],['cc@example.test','to@example.test'])

    def test_security_filter_also_removes_new_address_roles(self):
        raw=b'From: security@example.test\r\nTo: user@example.test\r\nCc: private@example.test\r\nSubject: Your verification code\r\n\r\nYour verification code is 123456'
        row=parse_message(raw,datetime.now(timezone.utc))
        self.assertEqual(row['classification'],'security_notice')
        self.assertEqual(row['to_emails'],[])
        self.assertEqual(row['cc_emails'],[])
