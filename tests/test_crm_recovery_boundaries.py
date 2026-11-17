"""Real CRM control flow with mocked database/principal data; no external I/O."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, Mock, patch
from fastapi import HTTPException
from app.access_control import Principal
from app.crm.operations import IntakeService
from app.leads.store import LeadStore


class CRMRecoveryBoundaries(unittest.TestCase):
    def setUp(self):
        self.p = Principal('actor', 'sales', 'Sales', frozenset({('crm', 'write_own')}))
        self.conn = MagicMock()
        self.conn.__enter__.return_value = self.conn
        self.cur = self.conn.cursor.return_value.__enter__.return_value
        self.saved = {'status': 'pg_saved', 'objects': {'customer': {'id': 42}}}
        self.cur.fetchone.return_value = ('sales', {}, 'old', datetime.now(timezone.utc)-timedelta(days=1), self.saved)
        self.connect = Mock(return_value=self.conn)

    def test_saved_result_rejected_after_sales_mapping_changes(self):
        fresh = Principal('actor', 'new-sales', 'Sales', frozenset({('crm', 'write_own')}))
        service = IntakeService(connect=self.connect, principal_loader=lambda actor:fresh)
        with self.assertRaises(HTTPException) as error:
            service.confirm(self.p, 'ci.original', 'request')
        self.assertEqual(error.exception.status_code, 403)
        self.assertEqual(self.cur.execute.call_count, 1)

    def test_saved_result_rejected_before_database_when_actor_changes(self):
        fresh = Principal('other', 'sales', 'Other', frozenset({('crm', 'write_own')}))
        service = IntakeService(connect=self.connect, principal_loader=lambda actor:fresh)
        with self.assertRaises(HTTPException) as error:
            service.confirm(self.p, 'ci.original', 'request')
        self.assertEqual(error.exception.status_code, 403)
        self.connect.assert_not_called()

    def test_applied_conversion_still_requires_current_snapshot_access(self):
        self.cur.fetchone.return_value = {'lead_id': 7, 'state': 'applied', 'customer_id': 42}
        store = LeadStore()
        with patch('app.leads.store.get_connection', return_value=self.conn), patch.object(
                store, '_snapshot', side_effect=HTTPException(404, '未找到本人线索')) as snapshot:
            with self.assertRaises(HTTPException) as error:
                store.convert(self.p, 'digest')
        self.assertEqual(error.exception.status_code, 404)
        snapshot.assert_called_once_with(self.cur, self.p, 7)

    def test_applied_conversion_returns_original_customer_after_snapshot_succeeds(self):
        self.cur.fetchone.return_value = {'lead_id': 7, 'state': 'applied', 'customer_id': 42}
        store = LeadStore()
        with patch('app.leads.store.get_connection', return_value=self.conn), patch.object(
                store, '_snapshot', return_value=({}, [], 'current')):
            self.assertEqual(store.convert(self.p, 'digest'), {'customer_id': 42})
        self.assertFalse(any(call.args[0].lstrip().startswith(('INSERT', 'UPDATE'))
                             for call in self.cur.execute.call_args_list))
