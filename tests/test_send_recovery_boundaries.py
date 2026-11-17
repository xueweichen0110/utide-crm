"""Offline sending-boundary checks using existing in-memory fixtures."""
import unittest
from unittest.mock import MagicMock, patch

from tests import test_mail_sending as fixtures
from app.mail.send_batch_store import SendBatchStore


class RecoveryBoundaries(unittest.TestCase):
    def test_accepted_receipt_failure_keeps_sending_and_blocks_replay(self):
        case = fixtures.ServiceTests('test_accepted_but_result_write_failed_never_resubmits')
        case.setUp()
        self.addCleanup(case.doCleanups)
        identifier = case.preview()
        request = {'action': 'send', 'send_id': identifier}
        case.ledger.finish = MagicMock(side_effect=OSError('receipt unavailable'))
        first = case.service.handle(case.actor, request, case.grant)
        second = case.service.handle(case.actor, request, case.grant)
        self.assertEqual(first['state'], 'outcome_unknown')
        self.assertEqual(second['state'], 'sending')
        self.assertEqual(len(case.calls), 1)
        self.assertEqual(case.ledger.rows[identifier]['state'], 'sending')

    def test_recovery_does_not_pause_active_worker(self):
        conn = MagicMock()
        conn.__enter__.return_value = conn
        conn.execute.return_value.fetchone.return_value = (False,)
        with patch('app.mail.send_batch_store.get_connection', return_value=conn):
            SendBatchStore().recover_status('actor', 'own@example.test', 'job')
        self.assertEqual(conn.execute.call_count, 1)

    def test_recovery_updates_only_running_when_lock_is_free(self):
        conn = MagicMock()
        conn.__enter__.return_value = conn
        conn.execute.return_value.fetchone.return_value = (True,)
        with patch('app.mail.send_batch_store.get_connection', return_value=conn):
            SendBatchStore().recover_status('actor', 'own@example.test', 'job')
        self.assertEqual(conn.execute.call_count, 2)
        sql, params = conn.execute.call_args.args
        self.assertIn("state='running'", sql)
        self.assertIn("state='paused'", sql)
        self.assertEqual(params, ('job', 'actor', 'own@example.test'))
