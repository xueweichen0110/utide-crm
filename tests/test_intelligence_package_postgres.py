"""Opt-in real PostgreSQL checks; never use an application's production DSN.

INTELLIGENCE_TEST_DSN must target a dedicated database whose name starts test_.
Only a random mi_test_* schema created by this test is dropped afterward.
"""
import os
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import psycopg
from psycopg import sql

from app.intelligence.repository import save_lead_signal, start_intelligence_run, finish_intelligence_run, fail_intelligence_run
from app.intelligence.crm_sync import Config, sync_once

DSN = os.getenv('INTELLIGENCE_TEST_DSN')
ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(DSN, 'set INTELLIGENCE_TEST_DSN to a dedicated test_ database')
class PostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = psycopg.connect(DSN)
        if not cls.conn.info.dbname.startswith('test_'):
            cls.conn.close()
            raise RuntimeError('Refusing integration tests outside a dedicated test_ database')
        cls.schema = 'mi_test_' + uuid.uuid4().hex
        with cls.conn.cursor() as cur:
            cur.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(cls.schema)))
            cur.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(cls.schema)))
        cls.conn.commit()
        cls.apply_migrations()

    @classmethod
    def apply_migrations(cls):
        paths = [ROOT / 'sql/001_intelligence_tables.sql', ROOT / 'sql/002_runtime.sql']
        if not paths[0].exists():
            paths = [ROOT / 'deploy/market-intelligence/sql/001_intelligence_tables.sql',
                     ROOT / 'deploy/market-intelligence/sql/002_runtime.sql']
        with cls.conn.cursor() as cur:
            for path in paths:
                query = '\n'.join(line for line in path.read_text(encoding='utf-8-sig').splitlines()
                                  if line.strip().upper() not in ('BEGIN;', 'COMMIT;'))
                cur.execute(query.replace('public.', cls.schema + '.'), prepare=False)
        cls.conn.commit()

    @classmethod
    def tearDownClass(cls):
        cls.conn.rollback()
        with cls.conn.cursor() as cur:
            cur.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(cls.schema)))
        cls.conn.commit()
        cls.conn.close()

    def setUp(self):
        self.conn.rollback()
        with self.conn.cursor() as cur:
            cur.execute('TRUNCATE lead_signals, intelligence_runs RESTART IDENTITY')
        self.conn.commit()
        self.signal = dict(product_name='P', company_name='C', signal_source='S',
                           source_record_id='X', signal_type='T', evidence='first')
        self.config = Config('lead_signals', 'https://example.test', {},
                             {'market_intelligence_code': 'CODE', 'evidence': 'E'},
                             {'market_intelligence_code': 'text', 'evidence': 'text'})

    def row(self):
        from psycopg.rows import dict_row
        with self.conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM lead_signals ORDER BY id LIMIT 1')
            row = cur.fetchone()
        self.conn.commit()
        return row

    def test_repeat_and_changed_payload(self):
        first = save_lead_signal(self.conn, self.signal)
        initial = self.row()
        self.assertEqual(first['action'], 'inserted')
        self.assertEqual(save_lead_signal(self.conn, self.signal)['action'], 'unchanged')
        self.assertEqual(self.row()['updated_at'], initial['updated_at'])
        changed = dict(self.signal, evidence='new')
        self.assertEqual(save_lead_signal(self.conn, changed)['action'], 'updated')
        self.assertEqual(self.row()['id'], first['id'])
        self.assertEqual(self.row()['evidence'], 'new')

    def test_migration_reentry_and_codes_above_one_million(self):
        with self.conn.cursor() as cur:
            cur.execute("SELECT setval(pg_get_serial_sequence('lead_signals', 'id'), 1000000, false)")
        self.conn.commit()
        save_lead_signal(self.conn, self.signal)
        self.assertEqual(self.row()['market_intelligence_code'], 'MI-1000000')
        self.apply_migrations()
        self.assertEqual(self.row()['market_intelligence_code'], 'MI-1000000')

    def test_database_error_does_not_break_failed_run_logging(self):
        run = start_intelligence_run(self.conn, 'P', 'S')
        with self.assertRaises(psycopg.Error):
            with self.conn.cursor() as cur:
                cur.execute('SELECT 1/0')
        fail_intelligence_run(self.conn, run, 'synthetic failure')
        with self.conn.cursor() as cur:
            cur.execute('SELECT run_status FROM intelligence_runs WHERE id=%s', (run,))
            self.assertEqual(cur.fetchone()[0], 'failed')

    def test_unknown_create_recovers_without_second_add(self):
        save_lead_signal(self.conn, self.signal)
        with patch('app.intelligence.crm_sync.lookup_matches', return_value=[]), \
             patch('app.intelligence.crm_sync.send_add_record', side_effect=TimeoutError('lost response')) as add:
            self.assertEqual(sync_once(self.conn, [self.config])['failed'], 1)
            self.assertEqual(self.row()['sync_status'], 'outcome_unknown')
            sync_once(self.conn, [self.config])
            add.assert_called_once()
        with patch('app.intelligence.crm_sync.lookup_matches', return_value=['REMOTE']), \
             patch('app.intelligence.crm_sync.send_update_record') as update:
            self.assertEqual(sync_once(self.conn, [self.config])['synced'], 1)
            update.assert_called_once()
            self.assertEqual(self.row()['wecom_record_id'], 'REMOTE')

    def test_duplicate_lookup_prevents_creation(self):
        save_lead_signal(self.conn, self.signal)
        with patch('app.intelligence.crm_sync.lookup_matches', return_value=['A', 'B']), \
             patch('app.intelligence.crm_sync.send_add_record') as add:
            self.assertEqual(sync_once(self.conn, [self.config])['failed'], 1)
            add.assert_not_called()

    def test_failed_first_row_does_not_starve_second_row(self):
        save_lead_signal(self.conn, self.signal)
        save_lead_signal(self.conn, dict(self.signal, source_record_id='Y'))
        with patch.dict(os.environ, {'CRM_SYNC_BATCH_SIZE': '1'}), \
             patch('app.intelligence.crm_sync.lookup_matches', side_effect=[['A', 'B'], []]), \
             patch('app.intelligence.crm_sync.send_add_record', return_value='REMOTE') as add:
            self.assertEqual(sync_once(self.conn, [self.config])['failed'], 1)
            self.assertEqual(sync_once(self.conn, [self.config])['synced'], 1)
            add.assert_called_once()

    def test_only_terminal_runs_synchronized(self):
        run = start_intelligence_run(self.conn, 'P', 'S')
        config = Config('intelligence_runs', 'https://example.test', {},
                        {'run_code': 'CODE'}, {'run_code': 'text'})
        with patch('app.intelligence.crm_sync.lookup_matches', return_value=[]), \
             patch('app.intelligence.crm_sync.send_add_record', return_value='REMOTE') as add:
            self.assertEqual(sync_once(self.conn, [config])['synced'], 0)
            add.assert_not_called()
            finish_intelligence_run(self.conn, run, 1, 1, 0)
            self.assertEqual(sync_once(self.conn, [config])['synced'], 1)
            self.assertEqual(sync_once(self.conn, [config])['synced'], 0)
            add.assert_called_once()


if __name__ == '__main__':
    unittest.main()
