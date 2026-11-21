import unittest

from app.mail.public_contact_intake import public_contact_evidence


class PublicContactEvidenceTests(unittest.TestCase):
    def test_three_sources_agree_and_no_person_is_invented(self):
        row = {'subject':'Supply partnership – Example Bio × Utide',
               'body_text':'Dear Example Bio Team,\nHello',
               'recipient_emails':['commerciale@examplebio.com']}
        self.assertEqual(public_contact_evidence(row),
                         ('Example Bio', 'Dear Example Bio Team,', 'commerciale@examplebio.com'))
        for change in (
            {'subject':'Supply partnership'},
            {'body_text':'Dear Alex,\nExample Bio Team'},
            {'recipient_emails':['commerciale@other.com']},
            {'recipient_emails':['commerciale@examplebio.com', 'sales@other.com']},
            {'refs':['other-message']},
        ):
            with self.subTest(change=change):
                self.assertIsNone(public_contact_evidence({**row, **change}))
