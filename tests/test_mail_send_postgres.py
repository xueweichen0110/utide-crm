"""Opt-in, synthetic, isolated-schema ledger tests. Never SMTP; never production."""
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
import os,threading,unittest,uuid
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
import psycopg
from psycopg import sql
from app.db import DB_CONFIG
from app.mail.sending import SendStore
from app.mail.send_batch_store import SendBatchStore
from scripts.migrate_mail_sending import migrate

class SendPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv('UTIDE_ALLOW_DB_TESTS')!='1':raise unittest.SkipTest('Explicit isolated PostgreSQL opt-in required')
        cls.database=DB_CONFIG.get('dbname') or ''
        if not cls.database.endswith(('_test','_dev')):raise RuntimeError('Only *_test/*_dev databases allowed')
        cls.schema='smtp_it_'+uuid.uuid4().hex;cls.stack=ExitStack()
        with psycopg.connect(**DB_CONFIG) as conn:conn.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(cls.schema)))
        cls.addClassCleanup(cls.cleanup_schema)
        with cls.connect() as conn:
            conn.execute('CREATE TABLE agent_users(wecom_userid TEXT PRIMARY KEY)')
            conn.execute("INSERT INTO agent_users VALUES('a'),('b')")
            conn.execute("CREATE TABLE mail_pilot_actions(id UUID PRIMARY KEY,actor_userid TEXT,mailbox TEXT,state TEXT DEFAULT 'draft_created',result TEXT)")
            conn.execute('CREATE TABLE utide_mail_schema_versions(version TEXT PRIMARY KEY,checksum TEXT NOT NULL)')
            for version in ('025_mail_send_actions','026_mail_send_batches'):
                assert migrate(conn,cls.database,True,version)['state']=='applied'
                assert migrate(conn,cls.database,True,version)['state']=='already_applied'
        cls.stack.enter_context(patch('app.mail.sending.get_connection',cls.connect))
        cls.stack.enter_context(patch('app.mail.send_batch_store.get_connection',cls.connect))
        cls.addClassCleanup(cls.stack.close)
    @classmethod
    def connect(cls):return psycopg.connect(**DB_CONFIG,options='-c search_path='+cls.schema)
    @classmethod
    def cleanup_schema(cls):
        if not cls.schema.startswith('smtp_it_') or not cls.database.endswith(('_test','_dev')):raise RuntimeError('Unsafe cleanup')
        with psycopg.connect(**DB_CONFIG) as conn:conn.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(cls.schema)))
    def setUp(self):
        with self.connect() as conn:conn.execute('TRUNCATE mail_send_batches,mail_send_actions,mail_pilot_actions CASCADE')
        self.store=SendStore();self.jobs=SendBatchStore();self.snapshot={'payload':{'to':'c@example.test','subject':'Hi','body':'Hello'},'raw_hash':'hash'}
    def draft(self):
        identifier=str(uuid.uuid4())
        with self.connect() as conn:conn.execute('INSERT INTO mail_pilot_actions(id,actor_userid,mailbox) VALUES(%s,%s,%s)',(identifier,'a','a@example.test'))
        return identifier
    def test_concurrent_previews_can_claim_same_draft_only_once(self):
        draft=self.draft();ids=[self.store.create('a','a@example.test',draft,self.snapshot) for _ in range(2)];barrier=threading.Barrier(2)
        def claim(index):barrier.wait();return self.store.claim('a','a@example.test',ids[index],'grant-'+str(index))
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(claim,range(2)))
        self.assertEqual(sorted(results),[False,True])
    def test_grant_cannot_submit_two_drafts(self):
        ids=[self.store.create('a','a@example.test',self.draft(),self.snapshot) for _ in range(2)]
        self.assertTrue(self.store.claim('a','a@example.test',ids[0],'same-grant'))
        self.assertFalse(self.store.claim('a','a@example.test',ids[1],'same-grant'))
    def test_owner_scoped_queue_and_live_worker_recovery(self):
        draft=self.draft();sid=self.store.create('a','a@example.test',draft,self.snapshot)
        job=self.jobs.create('a','a@example.test','request','approval','policy',None,[{'send_id':sid}],'review')
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):self.jobs.get('b','b@example.test',job['id'])
        approved=self.jobs.approve('a','a@example.test',job['id'],'approval','approval-grant');self.assertEqual(approved['state'],'queued')
        with self.jobs.lock('a','a@example.test',job['id']):
            self.jobs.state('a','a@example.test',job['id'],'running')
            self.jobs.recover_status('a','a@example.test',job['id'])
            self.assertEqual(self.jobs.get('a','a@example.test',job['id'])['state'],'running')
        self.jobs.recover_status('a','a@example.test',job['id'])
        self.assertEqual(self.jobs.get('a','a@example.test',job['id'])['state'],'paused')
    def test_cancelled_identical_preview_can_be_reviewed_as_a_new_job(self):
        first=self.jobs.create('a','a@example.test','same','h','v',None,[],'review')
        self.jobs.cancel('a','a@example.test',first['id'])
        self.assertIsNone(self.jobs.find('a','a@example.test','same'))
        second=self.jobs.create('a','a@example.test','same','h','v',None,[],'review')
        self.assertNotEqual(first['id'],second['id'])
    def test_cancelled_job_cannot_claim_a_message_after_imap_read(self):
        sid=self.store.create('a','a@example.test',self.draft(),self.snapshot)
        job=self.jobs.create('a','a@example.test','cancel-race','approval','policy',None,[{'send_id':sid}],'review')
        self.jobs.approve('a','a@example.test',job['id'],'approval','approval-grant')
        self.jobs.state('a','a@example.test',job['id'],'running')
        self.jobs.cancel('a','a@example.test',job['id'])
        self.assertFalse(self.store.claim('a','a@example.test',sid,'child-grant',
            batch_scope={'id':str(job['id']),'approval_hash':'approval'}))
        self.assertEqual(self.store.get('a','a@example.test',sid)['state'],'preview')
