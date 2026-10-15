import ast
import importlib.util
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec=importlib.util.spec_from_file_location('batch', ROOT / 'scripts' / 'batch_score_leads.py')
b=importlib.util.module_from_spec(spec); spec.loader.exec_module(b)

class Tests(unittest.TestCase):
    def test_rules_regression(self):
        row = dict(source='FDA 503B; APC', ai_customer_type='distributor',
                   ai_commercial_fit='Strong', ai_external_sourcing='Strong',
                   contact_name='Person', contact_email='test@example.com',
                   contact_phone='123', linkedin_url='profile', company_website='site')
        summary = dict(products='tirzepatide, semaglutide', signal_count=20,
                       max_lead_score=90, signal_sources='clinicaltrials.gov')
        self.assertEqual(b.calculate_result(row, summary)['ai_priority_score'], 100)
        self.assertEqual(b.calculate_result({}, {})['ai_priority_score'], 0)
        self.assertEqual([b.tier_from_score(v) for v in [49,50,69,70,84,85]],
                         ['C','B','B','A','A','S'])
    def test_cli(self):
        self.assertEqual(b.parse_args([]).limit,20)
        self.assertIsNone(b.parse_args(['--all']).limit)
        self.assertFalse(b.parse_args([]).apply)
        self.assertTrue(b.parse_args(['--ai','--apply','--only-unscored']).only_unscored)
    def judgment(self):
        r={k:'evidence' for k in b.JUDGMENT_TEXT_FIELDS}
        r.update(ai_external_sourcing='Strong',ai_commercial_fit='Strong',ai_confidence='High',ai_exact_product_match=[],ai_related_opportunity=[])
        return r
    def test_model_cannot_set_score(self):
        r=self.judgment(); r.update(ai_priority_score=100,contact_email='invented',id=99)
        self.assertEqual(set(b.validate_judgment(r)),set(b.JUDGMENT_FIELDS))
        self.assertEqual(b.calculate_result(b.validate_judgment(r),{})['ai_priority_score'],20)
    def test_invalid_and_cached(self):
        self.assertTrue(b.has_reusable_judgment(self.judgment()))
        for r in [[],{},dict(self.judgment(),ai_confidence='bogus'),dict(self.judgment(),ai_exact_product_match='drug')]:
            with self.assertRaises(ValueError): b.validate_judgment(r)
    def test_timeout(self):
        client=MagicMock(); client.chat.completions.create.side_effect=TimeoutError()
        with self.assertRaises(TimeoutError): b.judge_company(client,'model',{}, {}, [])
    def test_dry_run_and_duplicate(self):
        conn=MagicMock(); conn.__enter__.return_value=conn
        cur=conn.cursor.return_value.__enter__.return_value
        cur.fetchall.return_value=[{'id':1,'screening_id':'LS1','company_name':'A'}, {'id':2,'screening_id':'LS2','company_name':'D'}]
        with patch.object(b,'get_connection',return_value=conn), patch.object(b,'load_signal_summary',return_value={}),patch.object(b,'load_duplicate_company_keys',return_value={'d'}),patch.object(b,'persist_result') as save:
            self.assertEqual(b.main([]),0); save.assert_not_called()
        self.assertIn('READ ONLY',conn.execute.call_args.args[0])
    def test_apply_and_failure_continue(self):
        conn=MagicMock(); conn.__enter__.return_value=conn
        cur=conn.cursor.return_value.__enter__.return_value
        cur.fetchall.return_value=[{'id':1,'screening_id':'LS1','company_name':'A'},{'id':2,'screening_id':'LS2','company_name':'B'}]
        cur.fetchone.return_value=(0,)
        with patch.dict(b.os.environ,{'WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL':'test'}),patch.object(b,'get_connection',return_value=conn),patch.object(b,'load_signal_summary',return_value={}),patch.object(b,'load_duplicate_company_keys',return_value=set()),patch.object(b,'persist_result',side_effect=[RuntimeError(),None]) as save,patch('app.sync_engine.sync_lead_screening_results') as sync:
            self.assertEqual(b.main(['--apply']),1)
            self.assertEqual(save.call_count,2)
            sync.assert_called_once_with(conn,'test',record_ids=[2])
    def test_ai_batch_fallbacks_do_not_write(self):
        for error in [TimeoutError(), ValueError("invalid JSON")]:
            conn=MagicMock(); conn.__enter__.return_value=conn
            conn.cursor.return_value.__enter__.return_value.fetchall.return_value=[
                {'id':1,'screening_id':'LS1','company_name':'A'}]
            with patch.object(b,'get_connection',return_value=conn), patch.object(b,'load_signal_summary',return_value={}), patch.object(b,'load_duplicate_company_keys',return_value=set()), patch.object(b,'load_evidence',return_value=[]), patch.object(b,'judge_company',side_effect=error), patch.object(b,'persist_result') as save, patch('app.screening.lead_screening_runner.get_client'):
                self.assertEqual(b.main(['--ai']),0)
                save.assert_not_called()

    def test_product_json_and_unknown_fields(self):
        client=MagicMock()
        payload=self.judgment(); payload['ai_priority_score']=100
        client.chat.completions.create.return_value.choices=[
            SimpleNamespace(message=SimpleNamespace(content='```json\n'+b.json.dumps(payload)+'\n```'))]
        result=b.judge_company(client,'configured-model',{}, {}, [])
        self.assertNotIn('ai_priority_score',result)
        self.assertEqual(client.chat.completions.create.call_args.kwargs['model'],'configured-model')

    def test_zero_counts_as_scored(self):
        self.assertIn('ai_value_potential_score IS NULL',Path(ROOT / 'scripts' / 'batch_score_leads.py').read_text())
    def test_sync_filter(self):
        tree=ast.parse(Path(ROOT / 'app/sync_engine.py').read_text())
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='sync_lead_screening_results')
        ns={'get_pending_lead_screening_results':lambda conn:[{'id':1},{'id':2}], '_sync_records':MagicMock(), 'LEAD_SCREENING_FIELD_MAP':{},'LEAD_SCREENING_FIELD_TYPES':{}}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'sync','exec'),ns)
        ns['sync_lead_screening_results'](None,'test',record_ids=[2])
        self.assertEqual(ns['_sync_records'].call_args.args[2],[{'id':2}])

if __name__=='__main__': unittest.main()
