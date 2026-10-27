import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


class RateLimitTests(unittest.TestCase):
    def test_local_budget_stops_before_another_cli_invocation(self):
        from app.intelligence import cli_reader
        with tempfile.TemporaryDirectory() as d, patch.dict('os.environ', {
            'WECOM_CLI_STATE_FILE': str(Path(d)/'state.json'), 'WECOM_CLI_MIN_INTERVAL_SECONDS': '0'
        }), patch('app.intelligence.cli_reader.subprocess.run', return_value=SimpleNamespace(
            returncode=0, stdout='{"errcode":0}')) as run:
            with cli_reader.request_budget(1) as usage:
                cli_reader.call(['test'])
                with self.assertRaises(cli_reader.CliBudgetError):
                    cli_reader.call(['test'])
                self.assertEqual(usage['used'], 1)
            run.assert_called_once()

    def test_rate_error_persists_cooldown_and_blocks_next_process_call(self):
        from app.intelligence import cli_reader
        with tempfile.TemporaryDirectory() as d, patch.dict('os.environ', {
            'WECOM_CLI_STATE_FILE': str(Path(d) / 'state.json'), 'WECOM_CLI_COOLDOWN_SECONDS': '3600'
        }), patch('app.intelligence.cli_reader.subprocess.run', return_value=SimpleNamespace(
            returncode=1, stdout=json.dumps({'errcode': 850005}))) as run:
            with self.assertRaises(cli_reader.CliRateLimitError):
                cli_reader.call(['test'])
            self.assertTrue((Path(d) / 'state.json').exists())
            with self.assertRaises(cli_reader.CliRateLimitError):
                cli_reader.call(['test'])
            self.assertEqual(run.call_count, 1)


class BatchReadTests(unittest.TestCase):
    def config(self):
        from app.intelligence.crm_sync import Config
        return Config('intelligence_runs', 'https://example.test', {'doc_id': 'D'},
                      {'run_code': 'C', 'error_message': 'E'},
                      {'run_code': 'text', 'error_message': 'text'}, 'cli', '运行',
                      {'run_code': '编号', 'error_message': '错误'})

    def test_one_query_returns_records_and_detects_duplicate_code(self):
        from app.intelligence.cli_reader import read_batch
        with patch('app.intelligence.cli_reader.query', return_value=[
            {'RECORD_ID': 'R', '编号': 'IR-7', '错误': None},
            {'RECORD_ID': 'OTHER', '编号': 'IR-7', '错误': None}
        ]) as q:
            result = read_batch(self.config(), ['R'], ['IR-7'], {'C', 'E'})
            self.assertEqual(len(result), 2)
            q.assert_called_once()
            self.assertIn(' IN ', q.call_args.args[1])

    def test_saturated_or_omitted_projection_fails_closed(self):
        from app.intelligence.cli_reader import read_batch, CliReadError
        for rows in ([{'RECORD_ID': 'R', '编号': 'IR-7'}],
                     [{'RECORD_ID': str(i), '编号': 'IR-7', '错误': None} for i in range(1000)]):
            with patch('app.intelligence.cli_reader.query', return_value=rows):
                with self.assertRaises(CliReadError):
                    read_batch(self.config(), ['R'], ['IR-7'], {'C', 'E'})


class BatchSyncTests(unittest.TestCase):
    def test_duplicate_local_link_identifies_blocked_source_row(self):
        from unittest.mock import MagicMock
        from app.intelligence.crm_sync import Config, sync_linked_batch, RowSyncError
        config = Config('intelligence_runs', '', {}, {'run_code': 'C'}, {'run_code': 'text'}, provider='cli')
        row = dict(id=7, run_code='IR-7', wecom_record_id='R', run_status='success', run_finished_at=None)
        conn = MagicMock()
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchall.side_effect = [[row], [{'wecom_record_id': 'R'}]]
        with self.assertRaises(RowSyncError) as error:
            sync_linked_batch(conn, config, [7])
        self.assertEqual(error.exception.row_id, 7)

    def test_bad_linked_batch_does_not_block_other_table(self):
        from unittest.mock import MagicMock
        from app.intelligence.crm_sync import Config, sync_once
        conn = MagicMock()
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value = (True,)
        cur.fetchall.side_effect = [[(1,)], [(1, None)], [(2,)], [(2, None)]]
        configs = [Config(t, 'https://example.test', {}, {}, {}, provider='cli')
                   for t in ('lead_signals', 'intelligence_runs')]
        with patch('app.intelligence.cli_reader.check_cooldown'), patch(
            'app.intelligence.crm_sync.sync_linked_batch', side_effect=[ValueError('bad link'),
                dict(synced=1, failed=0, skipped=0, pending=0)]):
            result = sync_once(conn, configs)
        self.assertEqual((result['synced'], result['failed']), (1, 1))
        self.assertTrue(any('sync_last_attempt_at' in c.args[0] and c.args[0].startswith('UPDATE')
                            for c in cur.execute.call_args_list))

    def test_linked_batch_uses_two_reads_and_never_creates(self):
        from unittest.mock import MagicMock
        from app.intelligence.crm_sync import Config, sync_linked_batch
        config = Config('intelligence_runs', 'https://example.test', {},
                        {'run_code': 'C', 'error_message': 'E'},
                        {'run_code': 'text', 'error_message': 'text'}, provider='cli')
        row = dict(id=7, run_code='IR-7', error_message=None, wecom_record_id='R',
                   run_status='success', run_finished_at=None)
        conn = MagicMock()
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchall.side_effect = [[row], []]
        cur.fetchone.return_value = row
        with patch('app.intelligence.cli_reader.read_batch', side_effect=[
            [{'record_id': 'R', 'values': {'C': '', 'E': 'old'}}],
            [{'record_id': 'R', 'values': {'C': 'IR-7', 'E': None}}]
        ]) as read, patch('app.intelligence.crm_sync.send_update_record') as update, \
                patch('app.intelligence.crm_sync.send_add_record') as create:
            result = sync_linked_batch(conn, config, [7])
            self.assertEqual(result['synced'], 1)
            self.assertEqual(read.call_count, 2)
            update.assert_called_once()
            create.assert_not_called()

    def test_failed_readback_never_marks_synced(self):
        from unittest.mock import MagicMock
        from app.intelligence.crm_sync import Config, sync_linked_batch
        from app.intelligence.cli_reader import CliRateLimitError
        config = Config('intelligence_runs', 'https://example.test', {}, {'run_code': 'C'},
                        {'run_code': 'text'}, provider='cli')
        conn = MagicMock()
        cur = conn.cursor.return_value.__enter__.return_value
        row = dict(id=7, run_code='IR-7', wecom_record_id='R', run_status='success', run_finished_at=None)
        cur.fetchall.side_effect = [[row], []]
        cur.fetchone.return_value = row
        with patch('app.intelligence.cli_reader.read_batch', side_effect=[
            [{'record_id': 'R', 'values': {'C': ''}}], CliRateLimitError('limited')
        ]), patch('app.intelligence.crm_sync.send_update_record'):
            with self.assertRaises(CliRateLimitError):
                sync_linked_batch(conn, config, [7])
        self.assertFalse(any("sync_status = 'synced'" in call.args[0]
                             for call in cur.execute.call_args_list))
