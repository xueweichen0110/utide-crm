import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('runs_audit', Path(__file__).resolve().parents[1] / 'scripts/audit_intelligence_runs.py')


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.m)

    def row(self, **kw):
        return dict(product_name='P', source_name='S', run_started_at='2026-08-28 16:45:48',
                    run_finished_at='2026-08-28 16:45:49', run_code='', record_id='R') | kw

    def local(self, **kw):
        return self.row(id=92, run_code='IR-92', wecom_record_id=None) | kw

    def classify(self, local, remote):
        return self.m.audit(local, remote)[0]['category']

    def test_unique_unlinked(self):
        self.assertEqual(self.classify([self.local()], [self.row()]), 'link_candidate')

    def test_remote_multiplicity_blocks_link(self):
        self.assertEqual(self.classify([self.local()], [self.row(), self.row(record_id='R2')]), 'remote_key_conflict')

    def test_duplicate_requires_existing_target_with_same_code_and_key(self):
        local = [self.local(wecom_record_id='T')]
        self.assertEqual(self.classify(local, [self.row(), self.row(record_id='T', run_code='IR-92')]), 'duplicate_identity_verified')
        self.assertEqual(self.classify(local, [self.row()]), 'linked_target_missing')
        self.assertEqual(self.classify(local, [self.row(), self.row(record_id='T', run_code='IR-OTHER')]), 'linked_target_conflict')

    def test_missing_finish_is_candidate_only(self):
        result = self.m.audit([self.local()], [self.row(run_finished_at='')])[0]
        self.assertEqual(result['category'], 'no_exact_match')
        self.assertEqual(result['same_start_candidates'][0]['id'], 92)

    def test_duplicate_local_is_ambiguous(self):
        self.assertEqual(self.classify([self.local(), self.local(id=93)], [self.row()]), 'local_key_conflict')


if __name__ == '__main__':
    unittest.main()
