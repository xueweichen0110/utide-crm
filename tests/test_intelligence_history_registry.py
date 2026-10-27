import unittest
from unittest.mock import patch


class HistoryRegistryTests(unittest.TestCase):
    def test_registry_disappearing_after_activation_blocks_creation(self):
        import tempfile, json, os
        from pathlib import Path
        from app.intelligence.history import load_registry
        from app.intelligence.crm_sync import Config
        config = Config('intelligence_runs', '', {'doc_id': 'D-removal', 'sheet_id': 'T'}, {}, {})
        row = dict(record_id='R', product_name='P', source_name='S',
                   run_started_at='2026-09-01 09:00:00', run_finished_at='', run_code='')
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'history.json'
            p.write_text(json.dumps(dict(version=1, doc_id='D-removal', sheet_id='T', count=1, records=[row])))
            with patch.dict(os.environ, {'INTELLIGENCE_HISTORY_FILE': str(p)}):
                load_registry(config)
                p.unlink()
                with self.assertRaisesRegex(ValueError, 'disappeared'):
                    load_registry(config)

    def config(self):
        from app.intelligence.crm_sync import Config
        keys = ('run_code', 'product_name', 'source_name', 'run_started_at', 'run_finished_at')
        return Config('intelligence_runs', '', {'doc_id': 'D', 'sheet_id': 'T'},
                      {k: k for k in keys}, {k: 'text' for k in keys})

    def preflight(self, rows, registry):
        from unittest.mock import MagicMock
        from app.intelligence.runtime import preflight
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchall.return_value = []
        with patch('app.intelligence.runtime.connect', return_value=conn), \
             patch('app.intelligence.runtime.schema_check'), \
             patch('app.intelligence.runtime.load_configs', return_value=[self.config()]), \
             patch('app.intelligence.crm_sync.remote_records', return_value=rows), \
             patch('app.intelligence.history.load_registry', return_value=registry):
            return preflight(True)

    def test_preflight_exempts_only_reviewed_matching_id(self):
        old = dict(record_id='R', product_name='P', source_name='S',
                   run_started_at='2026-09-01 09:00:00', run_finished_at='')
        row = dict(record_id='R', values={k: v for k, v in old.items() if k != 'record_id'})
        result = self.preflight([row], {'R': old})
        self.assertEqual(result['intelligence_runs']['historical_rows_deferred'], 1)
        with self.assertRaisesRegex(ValueError, 'unlinked'):
            self.preflight([row | {'record_id': 'NEW'}], {'R': old})

    def test_duplicate_codes_are_not_exempt(self):
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            self.preflight([dict(record_id=r, values={'run_code': 'IR-7'}) for r in ('A', 'B')], {})

    def test_guard_failure_happens_before_create_intent_or_remote_add(self):
        from unittest.mock import MagicMock
        from app.intelligence.crm_sync import sync_row
        conn = MagicMock()
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value = dict(id=7, run_code='IR-7', wecom_record_id=None,
                                        run_status='success', run_finished_at=None, sync_create_attempted_at=None)
        with patch('app.intelligence.crm_sync.lookup_matches', return_value=[]), \
             patch('app.intelligence.history.guard_new_run', side_effect=ValueError('Historical overlap')), \
             patch('app.intelligence.crm_sync.send_add_record') as add:
            with self.assertRaisesRegex(ValueError, 'Historical'):
                sync_row(conn, self.config(), 7)
            add.assert_not_called()
            self.assertFalse(any("SET sync_create_attempted_at" in c.args[0] for c in cur.execute.call_args_list))

    def test_only_reviewed_categories_can_be_registered(self):
        from types import SimpleNamespace
        from app.intelligence.history import make_registry
        config = SimpleNamespace(table='intelligence_runs', lookup={'doc_id': 'D', 'sheet_id': 'T'})
        row = dict(record_id='R', run_code='', product_name='P', source_name='S',
                   run_started_at='2026-09-01 09:00:00', run_finished_at='')
        report = dict(summary={'unlinked_without_code': 1},
                      evidence=[dict(category='no_exact_match', remote=row)])
        result = make_registry(report, config, 'HASH')
        self.assertEqual(result['count'], 1)
        self.assertEqual(result['doc_id'], 'D')
        report['evidence'][0]['category'] = 'link_candidate'
        with self.assertRaises(ValueError):
            make_registry(report, config, 'HASH')

    def test_unregistered_blank_row_is_not_exempt(self):
        from app.intelligence.history import is_registered
        self.assertFalse(is_registered({}, {'record_id': 'NEW', 'product_name': 'P'}))

    def test_registered_id_with_changed_identity_is_rejected(self):
        from app.intelligence.history import is_registered
        old = dict(record_id='R', product_name='P', source_name='S',
                   run_started_at='2026-09-01 09:00:00', run_finished_at='')
        with self.assertRaises(ValueError):
            is_registered({'R': old}, old | {'product_name': 'OTHER'})
        self.assertTrue(is_registered({'R': old}, old))

    def test_new_run_matching_historical_start_is_blocked(self):
        from datetime import datetime, timezone
        from app.intelligence.history import guard_new_run
        from app.intelligence.crm_sync import Config
        config = Config('intelligence_runs', '', {}, {}, {})
        old = dict(record_id='R', product_name='P', source_name='S', run_started_at='2026-09-01 09:00:00')
        row = dict(product_name='P', source_name='S', run_started_at=datetime(2026, 9, 1, 1, tzinfo=timezone.utc))
        with patch('app.intelligence.history.load_registry', return_value={'R': old}):
            with self.assertRaisesRegex(ValueError, 'Historical'):
                guard_new_run(config, row)
            guard_new_run(config, row | {'product_name': 'OTHER'})

    def test_registry_bound_to_document_and_sheet(self):
        import tempfile, json, os
        from pathlib import Path
        from app.intelligence.history import load_registry
        from app.intelligence.crm_sync import Config
        config = Config('intelligence_runs', '', {'doc_id': 'D', 'sheet_id': 'T'}, {}, {})
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'history.json'
            p.write_text(json.dumps(dict(version=1, doc_id='OTHER', sheet_id='T', records=[])))
            with patch.dict(os.environ, {'INTELLIGENCE_HISTORY_FILE': str(p)}):
                with self.assertRaises(ValueError):
                    load_registry(config)
