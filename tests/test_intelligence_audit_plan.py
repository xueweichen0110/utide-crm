import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('audit_plan', Path(__file__).resolve().parents[1] / 'scripts/plan_intelligence_history.py')


class HistoryPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.m)

    def entry(self):
        common = dict(product_name='P', source_name='S', run_started_at='2026-08-28 10:00:00',
                      run_finished_at='2026-08-28 10:00:01', run_status='success')
        return dict(category='duplicate_identity_verified',
                    remote=dict(common, record_id='OLD', run_code='', records_found=''),
                    linked_target=dict(common, record_id='KEEP', run_code='IR-7', records_found='4'),
                    local_candidates=[dict(common, id=7, run_code='IR-7', wecom_record_id='KEEP')])

    def test_duplicate_plan_identifies_keep_and_candidate(self):
        plan = self.m.plan([self.entry()])
        row = plan['duplicate_candidates'][0]
        self.assertEqual((row['keep_record_id'], row['candidate_record_id']), ('KEEP', 'OLD'))

    def test_nonempty_different_value_requires_review(self):
        e = self.entry()
        e['remote']['records_found'] = '8'
        row = self.m.plan([e])['duplicate_candidates'][0]
        self.assertEqual(row['review_fields'], ['records_found'])

    def test_forged_verified_category_fails_closed(self):
        e = self.entry()
        e['linked_target']['run_code'] = 'IR-OTHER'
        with self.assertRaises(ValueError):
            self.m.plan([e])

    def test_unmatched_history_always_preserved(self):
        e = dict(category='no_exact_match', remote=dict(record_id='U', run_code='', product_name='P'),
                 local_candidates=[], same_start_candidates=[])
        p = self.m.plan([e])
        self.assertEqual(len(p['unmatched_preserve']), 1)
        self.assertEqual(p['duplicate_candidates'], [])

    def test_repeated_remote_id_rejected(self):
        with self.assertRaises(ValueError):
            self.m.plan([self.entry(), self.entry()])

    def test_csv_formula_is_escaped(self):
        self.assertEqual(self.m.csv_value('=1+1'), "'=1+1")
