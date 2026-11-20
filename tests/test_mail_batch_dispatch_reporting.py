"""Persisted approval must remain visible when background dispatch fails."""
import unittest
from unittest.mock import patch

from tests import test_mail_sending_batch as fixtures


class BatchDispatchReportingTests(unittest.TestCase):
    def test_rejected_dispatch_preserves_approval_and_returns_actionable_status(self):
        case = fixtures.BatchSendingTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        job = case.preview()['send_batch_id']
        with patch.object(case.executor, 'submit', side_effect=RuntimeError('private internal detail')):
            result = case.approve(job)
        self.assertEqual(result['state'], 'queued')
        self.assertEqual(result['send_batch_id'], job)
        self.assertEqual(result['dispatch_state'], 'unconfirmed')
        self.assertIn('不要重复', result['message'])
        self.assertIn('batch_status', result['message'])
        self.assertNotIn('private', result['message'])
        self.assertEqual(case.jobs.rows[job]['state'], 'queued')
        self.assertTrue(case.jobs.rows[job]['grant_key'])
        self.assertEqual(case.calls, [])
        self.assertEqual(case.executor.tasks, [])
