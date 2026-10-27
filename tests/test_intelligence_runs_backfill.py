import importlib.util
import unittest
from datetime import datetime, timezone
from pathlib import Path

spec = importlib.util.spec_from_file_location('runs_backfill', Path(__file__).resolve().parents[1] / 'scripts/backfill_linked_intelligence_runs.py')


class BackfillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.m)

    def test_existing_identity_accepts_blank_code_and_full_seconds(self):
        self.check()

    def check(self, **changes):
        local = dict(wecom_record_id='R', run_code='IR-7', product_name='P', source_name='S',
                     run_started_at=datetime(2026, 8, 28, 8, 45, 48, tzinfo=timezone.utc))
        values = dict(product_name='P', source_name='S', run_started_at='2026-08-28 16:45:48', run_code='') | changes
        fields = {k: k for k in values}
        self.m.check_target(local, dict(record_id='R', values=values), fields)

    def test_rounded_numeric_date_is_rejected(self):
        with self.assertRaises(ValueError):
            self.check(run_started_at=46262.69791667)

    def test_foreign_code_is_rejected(self):
        with self.assertRaises(ValueError):
            self.check(run_code='IR-OTHER')

    def test_different_source_is_rejected(self):
        with self.assertRaises(ValueError):
            self.check(source_name='OTHER')


if __name__ == '__main__':
    unittest.main()
