import os
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from app.intelligence import repository


class CollectionTests(unittest.TestCase):
    def test_openfda_network_error_does_not_leak_key(self):
        import requests
        from app.intelligence.collectors.openfda.client import request_openfda, OpenFDAError
        with patch('requests.get', side_effect=requests.Timeout('https://api.fda.gov?api_key=SECRET')):
            with self.assertRaises(OpenFDAError) as captured:
                request_openfda('/drug/ndc.json')
        self.assertNotIn('SECRET', str(captured.exception))

    def test_missing_source_id_rejected_before_sql(self):
        conn = MagicMock()
        with self.assertRaises(ValueError):
            repository.save_lead_signal(conn, dict(product_name='P', company_name='C',
                                                  signal_source='S', signal_type='T'))
        conn.cursor.assert_not_called()

    def test_unchanged_upsert_returns_existing_id(self):
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchone.side_effect = [None, (7,)]
        result = repository.save_lead_signal(conn, dict(product_name='P', company_name='C',
                            signal_source='S', signal_type='T', source_record_id='X'))
        self.assertEqual(result, {'id': 7, 'action': 'unchanged'})

    def test_failed_run_rolls_back_before_writing_log(self):
        conn = MagicMock()
        repository.fail_intelligence_run(conn, 1, 'failure')
        self.assertEqual(conn.mock_calls[0][0], 'rollback')


class SyncTests(unittest.TestCase):
    def test_update_encodes_empty_fields(self):
        from app.intelligence.crm_sync import build_values
        result = build_values({'evidence': None, 'lead_score': None},
                              {'evidence': 'E', 'lead_score': 'N'},
                              {'evidence': 'text', 'lead_score': 'number'}, clear_empty=True)
        self.assertEqual(result, {'E': [], 'N': None})

    def test_clear_readback_rejects_stale_remote_value(self):
        from app.intelligence.crm_sync import verify_cleared
        with patch('app.intelligence.crm_sync.list_smartsheet_records', return_value=[
            {'record_id': 'R', 'values': {'E': [{'type': 'text', 'text': 'stale'}]}}
        ]):
            with self.assertRaisesRegex(RuntimeError, 'clear'):
                verify_cleared(self.config(), 'R', {'E': []})

    def test_missing_required_mapping_placeholder_is_rejected(self):
        import json
        import tempfile
        from pathlib import Path
        from app.intelligence.crm_sync import load_configs
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fields.json'
            path.write_text(json.dumps({'lead_signals': {'market_intelligence_code':
                            {'id': 'REQUIRED_SIGNAL_CODE_FIELD_ID', 'type': 'text'}}}), encoding='utf-8')
            with patch.dict(os.environ, {'WECOM_FIELD_MAP_FILE': str(path)}):
                with self.assertRaisesRegex(ValueError, 'Missing CRM field'):
                    load_configs()

    def test_running_history_is_never_sent(self):
        from app.intelligence.crm_sync import Config, sync_row
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = {'run_status': 'running'}
        config = Config('intelligence_runs', 'https://example.test', {}, {}, {})
        with patch('app.intelligence.crm_sync.send_add_record') as add:
            self.assertEqual(sync_row(conn, config, 1), 'skipped')
            add.assert_not_called()

    def test_sync_once_obeys_lock_and_terminal_filter(self):
        from app.intelligence.crm_sync import sync_once, Config
        conn = MagicMock()
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value = (True,)
        cur.fetchall.return_value = []
        config = Config('intelligence_runs', 'https://example.test', {}, {}, {})
        self.assertEqual(sync_once(conn, [config])['failed'], 0)
        queries = [call.args[0] for call in cur.execute.call_args_list]
        self.assertTrue(any("run_status IN ('success', 'failed')" in q for q in queries))
        self.assertTrue(any('pg_advisory_unlock' in q for q in queries))
        self.assertTrue(any('ORDER BY sync_last_attempt_at NULLS FIRST, id' in q for q in queries))
        cur.fetchone.return_value = (False,)
        self.assertTrue(sync_once(conn, [config])['busy'])

    def row(self, **overrides):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        return dict(id=1, market_intelligence_code='MI-000001', updated_at=now,
                    wecom_record_id=None, sync_create_attempted_at=None, **overrides)

    def config(self):
        from app.intelligence.crm_sync import Config
        return Config('lead_signals', 'https://example.test', {},
                      {'market_intelligence_code': 'CODE'}, {'market_intelligence_code': 'text'})

    def test_create_intent_committed_before_remote_write(self):
        from app.intelligence.crm_sync import sync_row
        conn = MagicMock()
        row = self.row()
        conn.cursor.return_value.__enter__.return_value.fetchone.side_effect = [row, row]
        def create(*_):
            conn.commit.assert_called_once()
            queries = [call.args[0] for call in conn.cursor.return_value.__enter__.return_value.execute.call_args_list]
            self.assertTrue(any("sync_status = 'creating'" in q for q in queries))
            return 'REMOTE'
        with patch('app.intelligence.crm_sync.lookup_matches', return_value=[]), \
             patch('app.intelligence.crm_sync.send_add_record', side_effect=create):
            self.assertEqual(sync_row(conn, self.config(), 1), 'synced')

    def test_unknown_create_never_calls_add(self):
        from app.intelligence.crm_sync import sync_row
        conn = MagicMock()
        row = self.row()
        row['sync_create_attempted_at'] = row['updated_at']
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = row
        with patch('app.intelligence.crm_sync.lookup_matches', return_value=[]), \
             patch('app.intelligence.crm_sync.send_add_record') as add:
            with self.assertRaisesRegex(RuntimeError, 'unknown'):
                sync_row(conn, self.config(), 1)
            add.assert_not_called()

    def test_recovered_remote_row_is_updated(self):
        from app.intelligence.crm_sync import sync_row
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = self.row()
        with patch('app.intelligence.crm_sync.lookup_matches', return_value=['REMOTE']), \
             patch('app.intelligence.crm_sync.send_update_record') as update, \
             patch('app.intelligence.crm_sync.send_add_record') as add:
            self.assertEqual(sync_row(conn, self.config(), 1), 'synced')
            update.assert_called_once()
            add.assert_not_called()

    def test_concurrent_change_after_create_stays_pending(self):
        from app.intelligence.crm_sync import sync_row
        conn = MagicMock()
        row = self.row()
        newer = dict(row, updated_at=datetime(2026, 1, 2, tzinfo=timezone.utc))
        conn.cursor.return_value.__enter__.return_value.fetchone.side_effect = [row, newer]
        with patch('app.intelligence.crm_sync.lookup_matches', return_value=[]), \
             patch('app.intelligence.crm_sync.send_add_record', return_value='REMOTE'):
            self.assertEqual(sync_row(conn, self.config(), 1), 'pending')

    def test_failed_lookup_cannot_fall_back_to_create(self):
        from app.intelligence.crm_sync import sync_row
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = self.row()
        with patch('app.intelligence.crm_sync.lookup_matches', side_effect=RuntimeError('query failed')), \
             patch('app.intelligence.crm_sync.send_add_record') as add:
            with self.assertRaises(RuntimeError):
                sync_row(conn, self.config(), 1)
            add.assert_not_called()

    def test_existing_record_updates_without_lookup(self):
        from app.intelligence.crm_sync import sync_row
        conn = MagicMock()
        row = self.row()
        row['wecom_record_id'] = 'REMOTE'
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = row
        with patch('app.intelligence.crm_sync.lookup_matches') as lookup, \
             patch('app.intelligence.crm_sync.send_update_record') as update:
            self.assertEqual(sync_row(conn, self.config(), 1), 'synced')
            lookup.assert_not_called()
            update.assert_called_once()

    def test_only_two_tables(self):
        from app.intelligence.crm_sync import TABLES
        self.assertEqual(set(TABLES), {'lead_signals', 'intelligence_runs'})

    def test_only_market_intelligence_is_synced(self):
        from app.intelligence.crm_sync import SYNC_TABLES
        self.assertEqual(SYNC_TABLES, ('lead_signals',))

    def test_encode_false_zero_and_timestamp(self):
        from app.intelligence.crm_sync import build_values
        values = build_values({'b': False, 'n': 0, 'd': datetime(2026, 1, 1, tzinfo=timezone.utc)},
                              {'b': 'B', 'n': 'N', 'd': 'D'},
                              {'b': 'checkbox', 'n': 'number', 'd': 'date_time'})
        self.assertIs(values['B'], False)
        self.assertEqual(values['N'], 0)
        self.assertEqual(values['D'], '1767225600000')

    def test_uncertain_creation_must_not_create_again(self):
        from app.intelligence.crm_sync import choose_record
        with self.assertRaisesRegex(RuntimeError, 'unknown'):
            choose_record([], attempted=True)
        self.assertEqual(choose_record(['remote-7'], attempted=True), 'remote-7')
        self.assertIsNone(choose_record([], attempted=False))

    def test_duplicate_remote_codes_fail_closed(self):
        from app.intelligence.crm_sync import choose_record
        with self.assertRaisesRegex(RuntimeError, 'Duplicate'):
            choose_record(['a', 'b'], attempted=False)

    def test_default_scheduler_has_exactly_one_job_per_mode(self):
        from app.intelligence.runtime import build_scheduler
        for mode in ('collector', 'sync'):
            scheduler = build_scheduler(mode)
            self.assertEqual(len(scheduler.get_jobs()), 1)
            self.assertEqual(scheduler.get_jobs()[0].max_instances, 1)

    def test_collector_defaults_to_nine(self):
        from app.intelligence.runtime import build_scheduler
        original = os.environ.pop('MARKET_INTELLIGENCE_HOURS', None)
        try:
            scheduler = build_scheduler('collector')
            self.assertIn("hour='9'", str(scheduler.get_jobs()[0].trigger))
        finally:
            if original is not None:
                os.environ['MARKET_INTELLIGENCE_HOURS'] = original


if __name__ == '__main__':
    unittest.main()
