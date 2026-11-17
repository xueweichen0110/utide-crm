import json,unittest
from scripts.diagnose_send_draft import inspect
from app.mail.pilot import build_message

class DiagnosticTests(unittest.TestCase):
    def test_reports_plain_header_rewrite_without_exposing_content(self):
        old={'id':'11111111-1111-4111-8111-111111111111','mailbox':'own@example.test',
            'payload':{'to':'client@example.test','subject':'private-subject','body':'private-body'}}
        message=build_message(old['mailbox'],old['id'],old['payload'])
        message.replace_header('From','Sales <own@example.test>')
        result=inspect(message.as_bytes(),old)
        self.assertFalse(result['strict_content_match'])
        self.assertTrue(result['shared_parser_ok'])
        self.assertFalse(result['headers']['From']['matches_saved'])
        public=json.dumps(result)
        for secret in ('own@example.test','client@example.test','private-subject','private-body'):
            self.assertNotIn(secret,public)
    def test_changed_sender_remains_rejected(self):
        old={'id':'11111111-1111-4111-8111-111111111111','mailbox':'own@example.test',
            'payload':{'to':'client@example.test','subject':'S','body':'B'}}
        message=build_message(old['mailbox'],old['id'],old['payload'])
        message.replace_header('From','other@example.test')
        result=inspect(message.as_bytes(),old)
        self.assertFalse(result['shared_parser_ok'])
        self.assertEqual(result['shared_parser_reason'],'Changed sender')
