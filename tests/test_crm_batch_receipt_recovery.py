"""Real batch and confirmation flows; in-memory SQL responses, no PostgreSQL."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from app.access_control import Principal
from app.crm.batch import BatchStore, immutable_scope
from app.crm.operations import IntakeService


class BatchReceiptRecoveryTests(unittest.TestCase):
    def test_committed_confirmation_is_recovered_after_batch_result_failure_and_expiry(self):
        p = Principal('actor', 'sales', 'Sales', frozenset({('crm', 'write_own')}))
        batch = {'salesperson_userid': 'sales', 'state': 'approved', 'items': [
            {'row': 1, 'preview': {}, 'token': 'ci.original', 'approved': True,
             'review_state': 'ok', 'result': None}]}
        batch['scope_hash'] = immutable_scope(batch['items'])
        preview = ['sales', {'customer': {'customer_name': 'Synthetic'},
                           'contact': {'contact_name': 'Test'}}, 'snapshot',
                   datetime.now(timezone.utc)+timedelta(minutes=10), None]
        single = MagicMock()
        single.__enter__.return_value = single
        sc = single.cursor.return_value.__enter__.return_value
        sc.fetchone.side_effect = lambda: tuple(preview)
        def single_sql(sql, params):
            if sql.startswith('UPDATE crm_operation_previews'):
                preview[4] = params[0].obj
        sc.execute.side_effect = single_sql
        outer = MagicMock()
        outer.__enter__.return_value = outer
        bc = outer.cursor.return_value.__enter__.return_value
        bc.fetchone.side_effect = lambda: batch
        reject = [True]
        def batch_sql(sql, params):
            if sql.startswith('UPDATE'):
                if reject[0]:
                    reject[0] = False
                    raise RuntimeError('batch receipt unavailable')
                batch['items'][0]['result'] = params[1].obj
        bc.execute.side_effect = batch_sql
        intake = IntakeService(connect=lambda: single, principal_loader=lambda actor:p)
        with patch('app.crm.batch.get_connection', return_value=outer), \
             patch('app.crm.operations.assigned_owner', return_value=p), \
             patch('app.crm.operations.identity_exclusions', return_value={}), \
             patch('app.crm.operations.snapshot', return_value='snapshot'), \
             patch('app.crm.operations.similar_customers', return_value={'state': 'ok', 'items': []}), \
             patch('app.crm.operations.audit'), \
             patch('app.crm.operations.write_routed', return_value={'customer': {'id': 42, 'created': True}}) as writer:
            execute = lambda token: intake.confirm(p, token, 'request')
            with self.assertRaisesRegex(RuntimeError, 'batch receipt unavailable'):
                BatchStore().run_item(p, 'batch', 0, execute)
            self.assertIsNotNone(preview[4])
            self.assertIsNone(batch['items'][0]['result'])
            preview[3] = datetime.now(timezone.utc)-timedelta(days=1)
            self.assertTrue(BatchStore().run_item(p, 'batch', 0, execute))
            writer.assert_called_once()
            self.assertEqual(batch['items'][0]['result']['objects']['customer']['id'], 42)
            self.assertFalse(BatchStore().run_item(p, 'batch', 0, execute))
