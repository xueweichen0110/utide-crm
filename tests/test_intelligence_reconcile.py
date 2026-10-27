import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('reconcile_links', Path(__file__).resolve().parents[1] / 'scripts/reconcile_intelligence_links.py')


class ReconcileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def local(self, **extra):
        return dict(id=7, product_name='P', company_name='C', signal_source='S',
                    source_record_id='X', market_intelligence_code='MI-000007',
                    wecom_record_id=None) | extra

    def remote(self, **extra):
        return dict(record_id='R', product_name='P', company_name='C', signal_source='S',
                    source_record_id='X', market_intelligence_code='') | extra

    def test_unique_candidate_produces_only_link_plan(self):
        self.assertEqual(self.module.plan_links([self.local()], [self.remote()]), [
            {'id': 7, 'record_id': 'R', 'code': 'MI-000007'}])

    def test_existing_other_link_is_never_overwritten(self):
        with self.assertRaisesRegex(ValueError, 'already linked'):
            self.module.plan_links([self.local(wecom_record_id='OTHER')], [self.remote()])

    def test_multiple_remote_rows_matching_one_local_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Duplicate remote'):
            self.module.plan_links([self.local()], [self.remote(), self.remote(record_id='R2')])

    def test_multiple_local_candidates_rejected(self):
        with self.assertRaisesRegex(ValueError, 'unique local'):
            self.module.plan_links([self.local(), self.local(id=8)], [self.remote()])

    def test_completed_link_does_not_need_another_plan(self):
        self.assertEqual(self.module.plan_links([self.local(wecom_record_id='R')], [self.remote()]), [])


if __name__ == '__main__':
    unittest.main()
