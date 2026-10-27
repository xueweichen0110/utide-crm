import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('runs_links', Path(__file__).resolve().parents[1] / 'scripts/repair_intelligence_run_links.py')


class RunLinksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.m)

    def entry(self, **local):
        return dict(category='link_candidate', remote={'record_id': 'R'}, local_candidates=[
            dict(id=7, run_code='IR-7', wecom_record_id=None, run_status='success',
                 sync_create_attempted_at=None) | local])

    def test_only_unlinked_terminal_candidate(self):
        self.assertEqual(self.m.link_plan([self.entry()]), [{'id': 7, 'code': 'IR-7', 'record_id': 'R'}])

    def test_do_not_relink_or_accept_unknown_create(self):
        for changes in ({'wecom_record_id': 'OTHER'}, {'sync_create_attempted_at': 'date'}, {'run_status': 'running'}):
            with self.assertRaises(ValueError):
                self.m.link_plan([self.entry(**changes)])

    def test_repeated_candidate_rejected(self):
        with self.assertRaises(ValueError):
            self.m.link_plan([self.entry(), self.entry()])

    def test_other_categories_are_not_written(self):
        e = self.entry()
        e['category'] = 'linked_target_conflict'
        self.assertEqual(self.m.link_plan([e]), [])


if __name__ == '__main__':
    unittest.main()
