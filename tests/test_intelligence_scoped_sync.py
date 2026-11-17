import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch


class ScopeTests(unittest.TestCase):
    def test_unknown_first_row_is_quarantined_without_stalling_healthy_peer(self):
        from app.intelligence.scopes import consume_scopes, write_scope, load_scope
        from app.intelligence.crm_sync import RowSyncError
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (True,)
        confirmed = {101}
        def complete(conn, table, ids):
            return [i for i in ids if i in confirmed]
        def sync(conn, config, ids):
            if 1 in ids:
                raise RowSyncError(1, 'creation outcome unknown')
            confirmed.update(ids)
            return dict(synced=len(ids))
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d)
            p = directory/'scope.json'
            write_scope(p, self.ready())
            with patch('app.intelligence.scopes.scope_directory', return_value=directory), \
                 patch('app.intelligence.scopes.completed_ids', side_effect=complete), \
                 patch('app.intelligence.crm_sync.load_configs', return_value=self.configs()), \
                 patch('app.intelligence.history.load_registry', return_value={}), \
                 patch('app.intelligence.cli_reader.check_cooldown'), \
                 patch('app.intelligence.cli_reader.validate_fields'), \
                 patch('app.intelligence.scoped_writer.sync_scope_batch', side_effect=sync) as writer:
                consume_scopes(conn)
                self.assertEqual(writer.call_count, 1)
                state = load_scope(p)
                self.assertIn('1', state['blocked']['lead_signals'])
                state['retry_at'] = 0  # Advance fixture beyond its backoff.
                write_scope(p, state)
                result = consume_scopes(conn)
                self.assertEqual(result['phase'], 'blocked')
                self.assertEqual(writer.call_args.args[2], [2])
                self.assertEqual(load_scope(p)['done']['lead_signals'], [2])

    def ready(self):
        from app.intelligence.scopes import database_identity
        return dict(version=1, phase='ready', database=database_identity(),
                    ids={'lead_signals': [1, 2], 'intelligence_runs': [101]},
                    done={'lead_signals': [], 'intelligence_runs': []}, retry_at=0)

    def configs(self):
        from app.intelligence.crm_sync import Config
        return [Config(t, '', {'doc_id': 'D', 'sheet_id': t}, {'code': 'C'}, {'code': 'text'},
                       'cli', t, {'code': '编号'}) for t in ('lead_signals', 'intelligence_runs')]

    def test_read_failure_preserves_scope_and_does_not_fan_out(self):
        import time
        from app.intelligence.scopes import consume_scopes, write_scope, load_scope
        from app.intelligence.cli_reader import CliReadError
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (True,)
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d)
            p = directory / 'scope.json'
            write_scope(p, self.ready())
            with patch('app.intelligence.scopes.scope_directory', return_value=directory), \
                 patch('app.intelligence.scopes.completed_ids', return_value=[]), \
                 patch('app.intelligence.crm_sync.load_configs', return_value=self.configs()), \
                 patch('app.intelligence.history.load_registry', return_value={}), \
                 patch('app.intelligence.cli_reader.check_cooldown'), \
                 patch('app.intelligence.cli_reader.validate_fields'), \
                 patch('app.intelligence.cli_reader._state_path', return_value=directory/'cooldown'), \
                 patch('app.intelligence.scoped_writer.sync_scope_batch', side_effect=CliReadError('batch query unavailable')) as writer:
                result = consume_scopes(conn)
                self.assertTrue(result['deferred'])
                writer.assert_called_once()
                saved = load_scope(p)
                self.assertGreater(saved['retry_at'], time.time())
                self.assertEqual(saved['done']['lead_signals'], [])
                self.assertTrue(consume_scopes(conn)['idle'])
                self.assertEqual(writer.call_count, 1)

    def test_resume_skips_database_confirmed_rows_and_finishes_scope(self):
        from app.intelligence.scopes import consume_scopes, write_scope, load_scope
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (True,)
        confirmed = {1, 101}
        def complete(conn, table, ids):
            return [i for i in ids if i in confirmed]
        def sync(conn, config, ids):
            confirmed.update(ids)
            return dict(synced=len(ids))
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d)
            p = directory / 'scope.json'
            write_scope(p, self.ready())
            with patch('app.intelligence.scopes.scope_directory', return_value=directory), \
                 patch('app.intelligence.scopes.completed_ids', side_effect=complete), \
                 patch('app.intelligence.crm_sync.load_configs', return_value=self.configs()), \
                 patch('app.intelligence.history.load_registry', return_value={}), \
                 patch('app.intelligence.cli_reader.check_cooldown'), \
                 patch('app.intelligence.cli_reader.validate_fields'), \
                 patch('app.intelligence.scoped_writer.sync_scope_batch', side_effect=sync) as writer:
                result = consume_scopes(conn)
                self.assertEqual(result['phase'], 'done')
                self.assertEqual(writer.call_args.args[2], [2])
                self.assertEqual(load_scope(p)['done']['lead_signals'], [1, 2])

    def test_run_table_is_not_written_to_crm(self):
        from app.intelligence.scopes import consume_scopes, write_scope, load_scope
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (True,)
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d)
            p = directory / 'scope.json'
            write_scope(p, self.ready())
            with patch('app.intelligence.scopes.scope_directory', return_value=directory), \
                 patch('app.intelligence.scopes.completed_ids', return_value=[]), \
                 patch('app.intelligence.crm_sync.load_configs', return_value=self.configs()), \
                 patch('app.intelligence.history.load_registry', return_value={}), \
                 patch('app.intelligence.cli_reader.check_cooldown'), \
                 patch('app.intelligence.cli_reader.validate_fields'), \
                 patch('app.intelligence.scoped_writer.sync_scope_batch', return_value=dict(synced=2)) as writer:
                consume_scopes(conn)
                self.assertEqual(writer.call_count, 1)
                self.assertEqual(writer.call_args.args[1].table, 'lead_signals')
                self.assertEqual(load_scope(p)['done']['intelligence_runs'], [101])

    def test_scope_file_preserves_only_explicit_ids(self):
        from app.intelligence.scopes import write_scope, load_scope
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'scope.json'
            data = dict(version=1, phase='ready', ids={'lead_signals': [9], 'intelligence_runs': [101, 102]},
                        done={'lead_signals': [], 'intelligence_runs': []}, retry_at=0)
            write_scope(p, data)
            self.assertEqual(load_scope(p)['ids']['lead_signals'], [9])
            data['done']['intelligence_runs'] = [101]
            write_scope(p, data)
            self.assertEqual(load_scope(p)['done']['intelligence_runs'], [101])

    def test_idle_does_not_load_credentials_or_call_cli(self):
        from app.intelligence.scopes import consume_scopes
        with tempfile.TemporaryDirectory() as d, patch('app.intelligence.scopes.scope_directory', return_value=Path(d)), \
             patch('app.intelligence.crm_sync.load_configs') as configs:
            result = consume_scopes(MagicMock())
            self.assertEqual(result['idle'], True)
            configs.assert_not_called()

    def test_invalid_done_ids_fail_closed(self):
        from app.intelligence.scopes import load_scope
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'scope.json'
            p.write_text(json.dumps(dict(version=1, phase='ready', ids={'lead_signals': [9], 'intelligence_runs': []},
                                        done={'lead_signals': [8], 'intelligence_runs': []}, retry_at=0)))
            with self.assertRaises(ValueError):
                load_scope(p)


class NewBatchTests(unittest.TestCase):
    def test_foreign_duplicate_code_blocks_all_creates(self):
        from app.intelligence.scoped_writer import sync_scope_batch
        from app.intelligence.crm_sync import Config
        conn = MagicMock()
        row = dict(id=1, run_code='IR-1', run_status='success', run_finished_at=None,
                   wecom_record_id=None, sync_create_attempted_at=None)
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchall.return_value = [row]
        cur.fetchone.return_value = row
        cfg = Config('intelligence_runs', '', {}, {'run_code': 'C'}, {'run_code': 'text'}, provider='cli')
        with patch('app.intelligence.cli_reader.read_batch', return_value=[
            {'record_id': 'A', 'values': {'C': 'IR-1'}}, {'record_id': 'B', 'values': {'C': 'IR-1'}}
        ]), patch('app.intelligence.scoped_writer.send_add_record') as add:
            with self.assertRaises(ValueError):
                sync_scope_batch(conn, cfg, [1])
            add.assert_not_called()

    def test_two_new_rows_share_lookup_then_use_shared_writer(self):
        from app.intelligence.scoped_writer import sync_scope_batch
        from app.intelligence.crm_sync import Config
        conn = MagicMock()
        cur = conn.cursor.return_value.__enter__.return_value
        cur.rowcount = 1
        rows = [dict(id=i, run_code='IR-'+str(i), run_status='success', run_finished_at=None,
                     wecom_record_id=None, sync_create_attempted_at=None) for i in (1, 2)]
        cur.fetchall.return_value = rows
        cur.fetchone.side_effect = rows
        cfg = Config('intelligence_runs', 'https://example.test', {}, {'run_code': 'C'}, {'run_code': 'text'}, provider='cli')
        with patch('app.intelligence.cli_reader.read_batch', return_value=[]) as read, \
             patch('app.intelligence.scoped_writer.guard_new_run'), \
             patch('app.intelligence.scoped_writer.send_add_record', side_effect=['R1', 'R2']) as add, \
             patch('app.intelligence.scoped_writer.sync_linked_batch', return_value={'synced': 2}) as linked, \
             patch('app.intelligence.scoped_writer.time.sleep'):
            result = sync_scope_batch(conn, cfg, [1, 2])
        self.assertEqual(result['synced'], 2)
        read.assert_called_once()
        self.assertEqual(add.call_count, 2)
        linked.assert_called_once_with(conn, cfg, [1, 2])

    def test_unknown_create_never_adds_again(self):
        from app.intelligence.scoped_writer import sync_scope_batch
        from app.intelligence.crm_sync import Config
        conn = MagicMock()
        row = dict(id=1, run_code='IR-1', run_status='success', run_finished_at=None,
                   wecom_record_id=None, sync_create_attempted_at='old-intent')
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchall.return_value = [row]
        cur.fetchone.return_value = row
        cfg = Config('intelligence_runs', '', {}, {'run_code': 'C'}, {'run_code': 'text'}, provider='cli')
        with patch('app.intelligence.cli_reader.read_batch', return_value=[]), \
             patch('app.intelligence.scoped_writer.send_add_record') as add:
            with self.assertRaisesRegex(ValueError, 'unknown'):
                sync_scope_batch(conn, cfg, [1])
            add.assert_not_called()
