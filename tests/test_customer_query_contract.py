"""Synthetic customer query contract; no database or network access."""
import unittest
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
from app import api
from app.access_control import Principal

class CustomerQueryTests(unittest.TestCase):
    def setUp(self):
        self.p = Principal('a', 'sales-a', 'A', frozenset({('crm','read_own')}))
        self.db = MagicMock()
        self.cur = self.db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        self.cur.fetchall.return_value = []
        async def authenticate(request):
            request.state.request_id = 'synthetic-request'
            return self.p
        self.auth = patch.object(api.acl, 'authenticate', side_effect=authenticate)
        self.audit = patch.object(api.acl, 'audit')
        self.conn = patch.object(api, 'get_connection', self.db)
        for ctx in (self.auth, self.audit, self.conn):
            ctx.start(); self.addCleanup(ctx.stop)
        self.client = TestClient(api.app)

    def test_empty_query_executes_real_list(self):
        r = self.client.get('/api/customers/search?q=')
        self.assertEqual(r.status_code,200)
        self.cur.execute.assert_called_once()
        self.assertEqual(r.json()['actual_scope'],'own')
        self.assertFalse(r.json()['has_more'])

    def test_admin_own_requires_mapping(self):
        self.p = Principal('admin', None, 'Admin', frozenset({('crm','admin')}))
        self.assertEqual(self.client.get('/api/customers/search?q=&scope=own').status_code,403)
        self.db.assert_not_called()

    def test_pagination_has_more_and_no_total_claim(self):
        self.cur.fetchall.return_value = [tuple([i,'code','name']+[None]*10) for i in range(3)]
        r = self.client.get('/api/customers/search?q=x&limit=2&offset=2').json()
        self.assertEqual(r['count'],2)
        self.assertTrue(r['has_more'])
        self.assertEqual(r['next_offset'],4)
        self.assertNotIn('total',r)
        self.assertTrue(r['request_id'])

    def test_invalid_page_rejected(self):
        for query in ['limit=51','limit=0','offset=-1','scope=other']:
            self.assertEqual(self.client.get('/api/customers/search?q=x&'+query).status_code,422)

    def test_ten_sales_scope_cannot_expand(self):
        for i in range(10):
            self.p = Principal(f'u{i}',f's{i}','Sales',frozenset({('crm','read_own')}))
            self.client.get('/api/customers/search?q=&scope=accessible')
            params = self.cur.execute.call_args.args[1]
            self.assertEqual(params[1:3],(f's{i}',f's{i}'))
