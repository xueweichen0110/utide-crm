import json
import unittest
from app.mail.pilot import build_message
from scripts.diagnose_draft_edit import simulate


class EditDiagnosticTests(unittest.TestCase):
    def fixture(self, html):
        old = {'id': '11111111-1111-4111-8111-111111111111',
               'mailbox': 'private@example.test',
               'payload': {'to': '', 'subject': 'private subject', 'body': 'first\n\nmarker'}}
        message = build_message(old['mailbox'], old['id'], old['payload'])
        message.add_alternative(html, subtype='html')
        return message.as_bytes(), old

    def test_allowed_and_no_private_content_exported(self):
        raw, old = self.fixture('<div>first</div><div>marker</div>')
        result = simulate(raw, old, 'changed\n\nmarker')
        self.assertTrue(result['simulation_allowed'])
        for private in ('private@example.test', 'private subject', '<div>', 'marker', 'changed'):
            self.assertNotIn(private, json.dumps(result))

    def test_reports_actual_mapper_rejection(self):
        raw, old = self.fixture('<div>different</div>')
        result = simulate(raw, old, 'changed\n\nmarker')
        self.assertFalse(result['simulation_allowed'])
        self.assertEqual(result['stage'], 'parse_live')
        self.assertEqual(result['reason'], 'Plain and HTML content differ')

    def test_recovered_identity_uses_existing_parser_rules(self):
        raw, old = self.fixture('<div>first</div><div>marker</div>')
        from email import policy
        from email.parser import BytesParser
        message = BytesParser(policy=policy.default).parsebytes(raw)
        del message['X-Utide-Draft-ID']
        self.assertTrue(simulate(message.as_bytes(), old, 'changed\n\nmarker', recovered=True)['simulation_allowed'])
        self.assertFalse(simulate(message.as_bytes(), old, 'changed\n\nmarker')['simulation_allowed'])
