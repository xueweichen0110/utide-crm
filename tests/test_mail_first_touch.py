import unittest
from datetime import datetime, timezone
from app.mail.first_touch import first_touch, format_first_touch
from app.mappings.mail_workbench import encode_mail_workbench


class FirstTouchTests(unittest.TestCase):
    def test_unknown_remains_empty(self):
        self.assertIsNone(format_first_touch(None))

    def test_beijing_time_with_timezone(self):
        self.assertEqual(format_first_touch(datetime(2026, 11, 18, 5, 0, tzinfo=timezone.utc)),
                         '2026-11-18T13:00:00+08:00')

    def test_naive_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            format_first_touch(datetime(2026, 11, 18))

    def test_query_requires_sent_evidence_and_actor_mailbox(self):
        class Cursor:
            def execute(self, query, params):
                self.query, self.params = query, params
            def fetchone(self):
                return {'first_touch_at': None}
        cursor = Cursor()
        self.assertIsNone(first_touch(cursor, 3, 'sales-a', 'sales-a@example.test'))
        self.assertEqual(cursor.params, (3, 'sales-a', 'sales-a@example.test'))
        self.assertIn('MIN(m.sent_at)', cursor.query)
        self.assertIn("m.direction='outbound'", cursor.query)
        self.assertIn("m.event_kind='sent'", cursor.query)
        self.assertIn("l.state='linked'", cursor.query)

    def test_first_touch_is_text_and_no_placeholder_id(self):
        result = encode_mail_workbench({'first_touch_at': '2026-11-18T13:00:00+08:00'}, {},
                                       {'first_touch_at': 'confirmed-test-field'})
        self.assertEqual(result, {'confirmed-test-field': '2026-11-18T13:00:00+08:00'})
