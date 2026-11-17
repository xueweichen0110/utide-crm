import itertools
import unittest

from app.transition_contracts import check_transition


class TransitionContractsTests(unittest.TestCase):
    def test_state_gates_match_existing_expressions(self):
        originals = {
            'company.run': lambda s: s in ('queued', 'running'),
            'mail_batch.resume': lambda s: s == 'saving',
            'mail_batch.generate': lambda s: s != 'saving',
            'mail_batch.review': lambda s: s != 'saving',
            'mail_batch.save': lambda s: s == 'saving',
            'crm_batch.resume': lambda s: s == 'approved',
            'send_batch.run': lambda s: s == 'queued',
            'send.execute_prepared': lambda s: s == 'preview',
        }
        states = (None, '', 'queued', 'running', 'saving', 'approved', 'preview', 'cancelled', 'failed', 'completed')
        for action, original in originals.items():
            for state in states:
                with self.subTest(action=action, state=state):
                    self.assertEqual(check_transition({'state': state}, action)['allowed'], original(state))

    def test_composite_gates_match_existing_expressions(self):
        for state, match in itertools.product(('generating', 'saving', 'ready', 'cancelled'), (False, True)):
            self.assertEqual(check_transition({'state': state, 'version_matches': match}, 'mail_batch.edit_saved')['allowed'],
                             state not in ('generating', 'saving') and match)
        for phase, match in itertools.product(('queued', 'awaiting_review', 'completed'), (False, True)):
            self.assertEqual(check_transition({'phase': phase, 'round_matches': match}, 'research.review')['allowed'],
                             phase == 'awaiting_review' and match)

    def test_missing_fact_and_unknown_gate(self):
        self.assertFalse(check_transition({}, 'mail_batch.resume')['allowed'])
        self.assertEqual(check_transition({}, 'mail_batch.resume')['missing'][0]['fact'], 'state')
        self.assertFalse(check_transition({}, 'unknown')['allowed'])
