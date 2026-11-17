import unittest
from email import policy
from email.parser import BytesParser
from app.mail.pilot import build_message,read_draft_snapshot,DraftConflict
from tests.test_mail_pilot import FakeMailbox

class PlainCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.old={'id':'11111111-1111-4111-8111-111111111111','mailbox':'own@example.test',
            'payload':{'to':'client@example.test','subject':'S','body':'Hello'},'state':'draft_created'}
        self.box=FakeMailbox()
        self.message=build_message(self.old['mailbox'],self.old['id'],self.old['payload'])
    def read(self):
        self.box.source=self.message.as_bytes()
        return read_draft_snapshot(self.box,'Drafts',self.old)
    def test_trailing_newlines_are_compatible(self):
        self.message.set_content('Hello\n\n')
        self.assertEqual(self.read()['payload']['body'],'Hello')
        self.assertEqual(self.box.appended,[])
    def test_display_name_and_manual_plain_body_are_preserved(self):
        self.message.replace_header('From','Sales <own@example.test>')
        self.message.set_content('Hello\n\nManual signature')
        self.assertEqual(self.read()['payload']['body'],'Hello\n\nManual signature')
    def test_unsafe_identity_thread_and_recipients_remain_blocked(self):
        for name,value in [('From','other@example.test'),('Cc','extra@example.test'),('In-Reply-To','<other@example.test>')]:
            with self.subTest(header=name):
                self.message=build_message(self.old['mailbox'],self.old['id'],self.old['payload'])
                if name in self.message:self.message.replace_header(name,value)
                else:self.message[name]=value
                with self.assertRaises(DraftConflict):self.read()
    def test_attachment_remains_blocked(self):
        self.message.add_attachment(b'secret',maintype='application',subtype='octet-stream',filename='x.bin')
        with self.assertRaises(DraftConflict):self.read()
