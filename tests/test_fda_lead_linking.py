import importlib.util
import pathlib
import unittest
from unittest.mock import Mock, patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
linking = load('linking', 'app/fda_lead_linking.py')
client = load('client', 'app/wecom_client.py')

class MatchingTests(unittest.TestCase):
    def test_spacing_case_and_trailing_punctuation(self):
        self.assertEqual(linking.normalize_company_name('  QuVa  Pharma, Inc. '), 'quva pharma inc')
    def test_distinct_legal_entities_remain_distinct(self):
        for other in ['Quva Pharma LLC', 'Quva Pharmacy Inc', 'Quva Pharma Inc (TX)', 'Quva Pharma', 'Quva-Pharma Inc']:
            self.assertNotEqual(linking.normalize_company_name(other), linking.normalize_company_name('Quva Pharma Inc'))
    def test_no_joining_words(self):
        self.assertNotEqual(linking.normalize_company_name('AB C'), linking.normalize_company_name('A BC'))
    def test_empty_name(self):
        with self.assertRaises(ValueError):
            linking.choose_company(' ', [], 'name', client._plain_text_cell_value)
    def test_ambiguous(self):
        records = [{'record_id': str(i), 'values': {'name': 'Acme Inc.'}} for i in range(2)]
        with self.assertRaises(ValueError):
            linking.choose_company('Acme Inc', records, 'name', client._plain_text_cell_value)
    def test_exact_normalized_match(self):
        record = {'record_id': 'a', 'values': {'name': [{'text': 'ACME, Inc.'}]}}
        self.assertEqual(linking.choose_company('Acme Inc', [record], 'name', client._plain_text_cell_value), record)
    def test_relation_merge_keeps_existing(self):
        existing = linking.link_ids([{'record_id': 'b'}, {'record_id': 'a'}])
        self.assertEqual(sorted(set(existing) | {'b', 'c'}), ['a', 'b', 'c'])
    def test_bad_relation_fails_closed(self):
        with self.assertRaises(ValueError):
            linking.link_ids(['a'])

class ReaderTests(unittest.TestCase):
    def read(self):
        return client.list_smartsheet_records(corp_id='test', corp_secret='test', doc_id='d', sheet_id='s')
    @patch.object(client, '_get_access_token', return_value='test')
    @patch.object(client.requests, 'post')
    def test_pagination(self, post, token):
        post.side_effect = [Mock(json=lambda: {'errcode': 0, 'records': [{'record_id': '1', 'values': {}}], 'has_more': True, 'next_cursor': 'n'}),
                            Mock(json=lambda: {'errcode': 0, 'records': [{'record_id': '2', 'values': {}}], 'has_more': False})]
        self.assertEqual([r['record_id'] for r in self.read()], ['1', '2'])
        self.assertEqual(post.call_args.kwargs['json']['cursor'], 'n')
    @patch.object(client, '_get_access_token', return_value='test')
    @patch.object(client.requests, 'post')
    def test_api_failure_is_not_empty(self, post, token):
        post.return_value.json.return_value = {'errcode': 400, 'records': []}
        with self.assertRaises(RuntimeError):
            self.read()
    @patch.object(client, '_get_access_token', return_value='test')
    @patch.object(client.requests, 'post')
    def test_repeated_cursor(self, post, token):
        post.return_value.json.return_value = {'errcode': 0, 'records': [], 'has_more': True, 'next_cursor': 'n'}
        with self.assertRaises(RuntimeError):
            self.read()


class FakeConnection:
    def __init__(self, facilities):
        self.facilities = facilities
        self.journals = {}
        self.completed = []
    def cursor(self, **kwargs):
        owner = self
        class Cursor:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def execute(self, sql, params=()):
                self.rows = []
                if 'pg_try_advisory_lock' in sql: self.rows = [(True,)]
                elif 'SELECT * FROM fda_503b_facilities' in sql: self.rows = owner.facilities
                elif 'SELECT * FROM fda_503b_lead_links' in sql:
                    item = owner.journals.get(params[0]); self.rows = [item] if item else []
                elif 'INSERT INTO fda_503b_lead_links' in sql:
                    owner.journals[params[0]] = {'lead_record_id': params[2] if len(params) == 3 else None}
                elif sql.startswith('UPDATE fda_503b_facilities'): owner.completed.append(params[1])
            def fetchone(self): return self.rows[0] if self.rows else None
            def fetchall(self): return self.rows
        return Cursor()
    def commit(self): pass
    def rollback(self): pass

class WorkflowTests(unittest.TestCase):
    def setup_run(self, leads, fail_add=False, fail_reverse=False, source_field=True):
        import copy
        import sys
        sys.path.insert(0, str(ROOT))
        from app import wecom_client
        from app.mappings.lead_screening_results import LEAD_SCREENING_FIELD_MAP
        from app.mappings.fda_503b_facilities import FDA_503B_FIELD_MAP, FDA_503B_FIELD_TYPES
        facilities = [{'id': i, 'facility_name': 'Acme Inc', 'wecom_record_id': 'f'+str(i),
                       'source_url': 'https://example.org/fda', 'contact_name': 'Contact', 'contact_phone': '1234567890'} for i in (1,2)]
        db = FakeConnection(facilities)
        sheets = {'leads': leads, 'fda': [{'record_id': 'f'+str(i), 'values': {}} for i in (1,2)]}
        additions = []
        updates = []
        def read(**kwargs): return copy.deepcopy(sheets[kwargs['sheet_id']])
        def add(url, values):
            additions.append(values)
            if fail_add: raise RuntimeError('uncertain secret must not appear')
            sheets['leads'].append({'record_id': 'new', 'values': values})
            return 'new'
        def update(url, rid, values):
            if url == 'fda' and fail_reverse: raise RuntimeError('secret')
            updates.append((url, rid, values))
            next(r for r in sheets[url] if r['record_id'] == rid)['values'].update(values)
        config = {'leads': {'sheet_id': 'leads'}, 'fda': {'sheet_id': 'fda'}, 'lead_webhook': 'leads', 'fda_webhook': 'fda'}
        with patch.dict(LEAD_SCREENING_FIELD_MAP, {'contact_source_url': 'url' if source_field else None, 'contact_name': 'cn', 'contact_phone': 'cp'}), \
             patch.dict(FDA_503B_FIELD_MAP, {'ai_lead_record_ids': 'back', 'entered_ai_screening': 'done'}), \
             patch.dict(FDA_503B_FIELD_TYPES, {'ai_lead_record_ids': 'two_way_link_records', 'entered_ai_screening': 'checkbox'}), \
             patch.object(wecom_client, 'list_smartsheet_records', side_effect=read), \
             patch.object(wecom_client, 'send_add_record', side_effect=add), \
             patch.object(wecom_client, 'send_update_record', side_effect=update):
            report = linking.run(db, config=config, limit=2, apply=True)
            if not fail_add and not fail_reverse:
                report = linking.run(db, config=config, limit=2, apply=True)
        return db, sheets, additions, updates, report
    def test_two_facilities_create_once_and_rerun(self):
        db, sheets, adds, updates, report = self.setup_run([])
        self.assertEqual(len(adds), 1)
        self.assertEqual(linking.link_ids(sheets['leads'][0]['values']['f1e6un']), ['f1', 'f2'])
        self.assertTrue(all(r['action'] == 'linked' for r in report))
    def test_source_url_fallback(self):
        db, sheets, adds, updates, report = self.setup_run([], source_field=False)
        self.assertEqual(len(adds), 1)
        self.assertEqual(adds[0]['fa6nzk'][0]['text'], 'FDA 503B\nhttps://example.org/fda')
        self.assertNotIn('url', adds[0])

    def test_existing_links_and_content_retained(self):
        lead = {'record_id': 'old', 'values': {'fPMGcR': 'Acme Inc', 'f1e6un': [{'record_id': 'prior'}], 'notes': 'keep'}}
        db, sheets, adds, updates, report = self.setup_run([lead])
        self.assertEqual(adds, [])
        self.assertEqual(linking.link_ids(sheets['leads'][0]['values']['f1e6un']), ['f1','f2','prior'])
        self.assertEqual(sheets['leads'][0]['values']['notes'], 'keep')
    def test_unknown_add_stops_entire_batch(self):
        db, sheets, adds, updates, report = self.setup_run([], fail_add=True)
        self.assertEqual(len(adds), 1)
        self.assertEqual(db.completed, [])
        self.assertIsNone(db.journals[1]['lead_record_id'])
        self.assertNotIn('secret', str(report))
    def test_reverse_failure_does_not_mark_complete(self):
        db, sheets, adds, updates, report = self.setup_run([], fail_reverse=True)
        self.assertEqual(db.completed, [])
        self.assertEqual(db.journals[1]['lead_record_id'], 'new')
        self.assertEqual(report[0]['action'], 'blocked')

if __name__ == '__main__':
    unittest.main()
