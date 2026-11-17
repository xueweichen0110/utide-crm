"""Duplicate hints must decorate the intake preview without ever blocking it."""
import unittest
from unittest.mock import MagicMock, patch

from app.crm.operations import IntakePayload, similar_customers


class SimilarCustomersTests(unittest.TestCase):
    def setUp(self):
        self.cur = MagicMock()

    def test_returns_fuzzy_candidates(self):
        public = {'items': [{'candidate_ref': 'r1', 'company_name': 'Acme', 'match': '疑似同一公司，请人工核对'}],
                  'truncated': False}
        with patch('app.leads.store.fuzzy_candidates', return_value=({}, public)):
            out = similar_customers(self.cur, 'Acme Peptides')
        self.assertEqual(out['state'], 'ok')
        self.assertEqual(out['items'][0]['company_name'], 'Acme')
        self.assertFalse(out['truncated'])

    def test_degrades_to_unavailable_instead_of_raising(self):
        with patch('app.leads.store.fuzzy_candidates', side_effect=RuntimeError('pg_trgm missing')):
            out = similar_customers(self.cur, 'Acme')
        self.assertEqual(out, {'state': 'unavailable', 'items': []})

    def test_caps_the_list_at_five(self):
        public = {'items': [{'candidate_ref': str(i), 'company_name': f'C{i}', 'match': '疑似同一公司，请人工核对'}
                            for i in range(8)], 'truncated': False}
        with patch('app.leads.store.fuzzy_candidates', return_value=({}, public)):
            out = similar_customers(self.cur, 'Acme')
        self.assertEqual(len(out['items']), 5)
        self.assertTrue(out['truncated'])

    def test_preview_exposes_the_hint_and_keeps_the_token(self):
        service_state = {}

        class FakeCursor:
            connection = MagicMock()

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, *a, **k):
                service_state['inserted'] = True

            def fetchone(self):
                return None

        class FakeConn:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def cursor(self):
                return FakeCursor()

        from app.crm.operations import IntakeService
        service = IntakeService(connect=lambda: FakeConn())
        payload = IntakePayload(customer={'customer_name': 'Acme Peptides'})
        principal = MagicMock()
        principal.userid = 'u1'
        principal.salesperson_id = 'sales-1'
        with patch('app.crm.operations.authorize'), \
                patch('app.crm.operations.snapshot', return_value='hash'), \
                patch('app.crm.operations.similar_customers',
                      return_value={'state': 'ok', 'items': [{'company_name': 'Acme'}], 'truncated': False}):
            out = service.preview(principal, payload)
        self.assertTrue(out['confirmation_token'].startswith('ci.'))
        self.assertEqual(out['preview']['similar_customers']['items'][0]['company_name'], 'Acme')
        self.assertTrue(service_state.get('inserted'))


if __name__ == '__main__':
    unittest.main()

class SimilarCursorContractTests(unittest.TestCase):
    def test_fuzzy_lookup_uses_dictionary_rows_instead_of_default_tuple_cursor(self):
        from psycopg.rows import dict_row
        outer=MagicMock();reader=outer.connection.cursor.return_value.__enter__.return_value
        def require_dictionary(cursor,data,**options):
            self.assertTrue(options.get('customer_only'))
            if cursor is not reader:raise TypeError('tuple indices must be integers or slices, not str')
            return {},{'items':[],'truncated':False}
        with patch('app.leads.store.fuzzy_candidates',side_effect=require_dictionary):
            result=similar_customers(outer,'关联验收-A')
        self.assertEqual(result['state'],'ok')
        outer.connection.cursor.assert_called_once_with(row_factory=dict_row)

class BatchFuzzyIsolationTests(unittest.TestCase):
    def test_exclusions_are_applied_in_sql_before_limit_and_leave_external_candidates(self):
        from app.leads.store import fuzzy_candidates
        cur=MagicMock()
        cur.fetchall.return_value=[{'kind':'customer','id':999,'name':'External Acme','score':0.6}]
        _,public=fuzzy_candidates(cur,{'name_key':'acme'},excluded_customer_ids=[101])
        sql,params=cur.execute.call_args.args
        self.assertIn('NOT (id = ANY(%s::bigint[]))',sql)
        self.assertLess(sql.index('ANY('),sql.index('LIMIT 11'))
        self.assertEqual(params,('acme','acme',[101],'acme','acme',[]))
        self.assertEqual(public['items'][0]['company_name'],'External Acme')

    def test_internal_exclusions_do_not_authorize_external_duplicate(self):
        from app.crm.operations import IntakeService
        from datetime import datetime,timedelta,timezone
        from app.access_control import Principal
        p=Principal('a','a','A',frozenset({('crm','write_own')}))
        db=MagicMock();cur=db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value=('a',{'customer':{'customer_name':'Acme'},'contact':{'contact_name':'Ann'}},'new-customer',datetime.now(timezone.utc)+timedelta(minutes=5),None)
        with patch('app.crm.operations.snapshot',return_value='new-customer') as guard,patch('app.crm.operations.similar_customers',return_value={'state':'ok','items':[{'company_name':'External Acme'}]}) as fuzzy,patch('app.crm.operations.apply_objects') as writer:
            with self.assertRaisesRegex(ValueError,'疑似重复'):IntakeService(db,lambda uid:p).confirm(p,'ci.token','r',batch_customer_ids=[101])
            fuzzy.assert_called_once_with(cur,'Acme',excluded_customer_ids=[101])
            guard.assert_called_once();writer.assert_not_called()

