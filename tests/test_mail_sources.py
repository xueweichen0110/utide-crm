import unittest
from datetime import datetime, timezone

from app.mail.sources import canonical_source, canonical_sources, normalize_source


class SourceLabelTests(unittest.TestCase):
    def test_case_space_and_punctuation_do_not_split_one_source(self):
        values = ['APC', ' apc ', 'APC.', 'a-p_c']
        self.assertEqual({normalize_source(value) for value in values}, {'apc'})
        aliases = {'apc': {'id': 'apc', 'name': 'APC'}}
        self.assertEqual({canonical_source(value, value, aliases)['source_id'] for value in values}, {'apc'})

    def test_configured_alias_maps_to_stable_id_but_keeps_display_name(self):
        aliases = {'apc': {'id': 'apc', 'name': 'APC'},
                   'fdacder': {'id': 'fda', 'name': 'FDA'}}
        self.assertEqual(canonical_source('', 'FDA CDER', aliases),
                         {'source_id': 'fda', 'source_name': 'FDA'})
        self.assertEqual(canonical_source('DACT', '', aliases),
                         {'source_id': 'dact', 'source_name': 'DACT'})

    def test_missing_source_stays_unknown(self):
        self.assertEqual(canonical_source('', ''), {'source_id': '', 'source_name': '来源未知'})
        self.assertEqual(canonical_source('', '来源未知'), {'source_id': '', 'source_name': '来源未知'})

    def test_duplicate_labels_collapse_and_keep_earliest_import(self):
        rows = [
            {'source_id': 'APC', 'source_name': 'APC', 'imported_at': datetime(2026, 11, 2, tzinfo=timezone.utc)},
            {'source_id': 'apc', 'source_name': 'apc', 'imported_at': datetime(2026, 11, 1, tzinfo=timezone.utc)},
        ]
        result = canonical_sources(rows, {})
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['source_id'], 'apc')
        self.assertEqual(result[0]['imported_at'], datetime(2026, 11, 1, tzinfo=timezone.utc))


if __name__ == '__main__':
    unittest.main()
