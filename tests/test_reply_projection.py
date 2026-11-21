import os
import unittest
from unittest.mock import patch
from app.mail.reply_projection import append_reply_advice


class Cursor:
    def __init__(self, result):
        self.rows = iter([{'name': 'mail_reply_analysis'}, result])

    def execute(self, *args):
        self.last_query = args

    def fetchone(self):
        return next(self.rows)


class ProjectionTests(unittest.TestCase):
    @patch('app.mail.business_screening.projection_gate', return_value=True)
    @patch.dict(os.environ, {'UTIDE_MAIL_REPLY_ANALYSIS_ENABLED': '1', 'UTIDE_MAIL_SCREENING_ENABLED': '1'})
    def test_candidates_are_not_score_versions_or_mail_bodies(self, gate):
        c = Cursor({'state': 'candidate', 'interaction_id': 12, 'input_hash': 'a'*64,
                    'id': 12, 'actor_userid': 'nep', 'mailbox': 'nep@example.test',
                    'result': {'summary': 'Requested CoA', 'next_action': 'Verify batch document'}})
        values = {'body': 'original body', 'score_result_version': 'existing-score',
                  'development_advice': 'Original scoring suggestion'}
        append_reply_advice(c, values, 'prospect', 3, 'nep', {'development_advice': 'field'})
        self.assertIn('RA-12-', values['development_advice'])
        self.assertIn('\u5019\u9009', values['development_advice'])
        self.assertIn('Original scoring suggestion', values['development_advice'])
        self.assertEqual(values['body'], 'original body')
        self.assertEqual(values['score_result_version'], 'existing-score')

    @patch('app.mail.business_screening.projection_gate', return_value=True)
    @patch.dict(os.environ, {'UTIDE_MAIL_REPLY_ANALYSIS_ENABLED': '1', 'UTIDE_MAIL_SCREENING_ENABLED': '1'})
    def test_overflow_stops_without_truncation(self, gate):
        c = Cursor({'state': 'adopted', 'interaction_id': 12, 'input_hash': 'a'*64,
                    'id': 12, 'actor_userid': 'nep', 'mailbox': 'nep@example.test',
                    'result': {'summary': 'x'*4000, 'next_action': 'followup'}})
        with self.assertRaises(ValueError):
            append_reply_advice(c, {}, 'mail', 12, 'nep', {'development_advice': 'field'}, limit=100)
