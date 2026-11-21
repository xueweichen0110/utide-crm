import unittest
from email.message import EmailMessage

from scripts.refetch_mail_headers_20261119 import clean_mid, parse_headers


def sample():
    message = EmailMessage()
    message['From'] = 'Corey <coreyqi0622@gmail.com>'
    message['To'] = 'Richard <richard.fielder@jrftechnology.com>'
    message['Cc'] = 'assistant@jrftechnology.com'
    message['Subject'] = 'Re: Sublingual peptide follow-up'
    message['References'] = '<a@example.com> <b@example.com>'
    message['In-Reply-To'] = '<b@example.com>'
    message['Message-ID'] = '<c@example.com>'
    message.set_content('body text that must never be printed')
    return message.as_bytes()


class ParseTests(unittest.TestCase):
    def test_roles_are_separated(self):
        value = parse_headers(sample())
        self.assertEqual(value['to'], ['richard.fielder@jrftechnology.com'])
        self.assertEqual(value['cc'], ['assistant@jrftechnology.com'])
        self.assertEqual(value['from'], ['coreyqi0622@gmail.com'])

    def test_reply_chain_order(self):
        value = parse_headers(sample())
        self.assertEqual(value['refs'], ['a@example.com', 'b@example.com'])

    def test_message_id_cleaned(self):
        self.assertEqual(parse_headers(sample())['message_id'], 'c@example.com')

    def test_no_body_leaked(self):
        value = parse_headers(sample())
        self.assertNotIn('body_text', value)
        self.assertFalse(any('body text' in str(item) for item in value.values()))

    def test_missing_headers(self):
        message = EmailMessage()
        message['Subject'] = 'plain'
        value = parse_headers(message.as_bytes())
        self.assertEqual(value['to'], [])
        self.assertEqual(value['refs'], [])
        self.assertIsNone(value['message_id'])


class CleanTests(unittest.TestCase):
    def test_strips_brackets(self):
        self.assertEqual(clean_mid('<a@b>'), 'a@b')

    def test_rejects_whitespace(self):
        self.assertIsNone(clean_mid('a b'))

    def test_rejects_empty(self):
        self.assertIsNone(clean_mid(''))


if __name__ == '__main__':
    unittest.main()
