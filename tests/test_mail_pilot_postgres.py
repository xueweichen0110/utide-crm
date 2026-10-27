"""Opt-in integration: isolated schema, synthetic mail, no IMAP or production data."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import unittest
from contextlib import ExitStack
from datetime import datetime, timezone, timedelta
from unittest.mock import patch

import psycopg
from psycopg import sql
from fastapi import HTTPException
from app.db import DB_CONFIG
from app.mail.store import MailStore
from app.mail.pilot import PilotService
from app.mail.sync import persist_batch, refresh_lead_states, reconcile_threads
from test_mail_pilot import CONFIG, FakeMailbox
from app.access_control import Principal

ROOT = Path(__file__).resolve().parents[1]


class MailPilotPostgres(unittest.TestCase):
    def test_standalone_draft_persists_without_crm_target_or_recipient(self):
        principal=Principal('pilot-a',None,'Admin A',frozenset({('mail:a@example.test','read_own'),('mail:a@example.test','write_own')}))
        mailbox=FakeMailbox()
        service=PilotService(MailStore(),lambda uid:principal,lambda uid:(mailbox,'Drafts'),lambda uid:'Admin signature')
        proposal=service.handle(principal,dict(action='draft',subject='Standalone meeting notes',body='Draft before recipient is known'))
        self.assertEqual(service.confirm(principal,proposal['confirmation_token'])['state'],'draft_created')
        self.assertEqual(len(mailbox.appended),1)

    @classmethod
    def setUpClass(cls):
        if os.getenv('UTIDE_ALLOW_DB_TESTS') != '1' or not (DB_CONFIG.get('dbname') or '').endswith(('_dev','_test')):
            raise unittest.SkipTest('Requires explicit UTIDE_ALLOW_DB_TESTS=1 and dedicated *_dev/*_test DB')
        cls.schema = 'mail_test_' + secrets.token_hex(6)
        cls.stack = ExitStack()
        cls.connect = staticmethod(lambda: psycopg.connect(**DB_CONFIG, options=f'-c search_path={cls.schema},pg_catalog'))
        with psycopg.connect(**DB_CONFIG,autocommit=True) as c:
            c.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(cls.schema)))
        try:
            with cls.connect() as c:
                c.execute('''CREATE TABLE agent_users(wecom_userid TEXT PRIMARY KEY);
                    CREATE TABLE customers(id BIGINT PRIMARY KEY,customer_name TEXT,salesperson_userid TEXT,status TEXT);
                    CREATE TABLE contacts(id BIGINT PRIMARY KEY,customer_id BIGINT,email TEXT);
                    CREATE TABLE lead_screening_results(id BIGINT PRIMARY KEY,company_name TEXT,contact_email TEXT,
                      outreach_owner_userid TEXT,do_not_contact BOOLEAN DEFAULT FALSE,email_send_count INTEGER DEFAULT 0,
                      contacted_at TIMESTAMPTZ,last_email_sent_at TIMESTAMPTZ,outbound_email_message_id TEXT,email_last_checked_at TIMESTAMPTZ,
                      email_delivery_status TEXT DEFAULT 'unknown',email_reply_status TEXT DEFAULT 'unknown',
                      next_followup_at TIMESTAMPTZ,outreach_status TEXT DEFAULT 'not_contacted',sync_status TEXT,updated_at TIMESTAMPTZ);
                    CREATE TABLE outreach_email_events(id BIGSERIAL PRIMARY KEY,lead_id BIGINT,mailbox TEXT,message_id TEXT,
                      event_kind TEXT,occurred_at TIMESTAMPTZ,UNIQUE(mailbox,message_id,lead_id));
                    INSERT INTO agent_users VALUES('pilot-a'),('pilot-b');
                    INSERT INTO lead_screening_results(id,company_name,contact_email,outreach_owner_userid)
                    VALUES(1,'Alpha','client@example.test','pilot-a'),(2,'Beta','other@example.test','pilot-b');''')
                c.commit()
                c.execute((ROOT/'sql/015_resource_permissions_schema_only.sql').read_text(encoding='utf-8'))
                c.execute((ROOT/'dev/customer_email_interactions.sql').read_text(encoding='utf-8'))
                c.execute('''INSERT INTO customer_email_interactions
                    (message_id,mailbox,direction,body_text,salesperson_id,ai_summary,response_status,raw_data)
                    VALUES ('manual@example.test','a@example.test','inbound','Legacy body',42,
                            'Legacy AI summary','handled','{"keep":true}'::jsonb)''')
                c.commit()
                c.execute((ROOT/'sql/016_mail_pilot.sql').read_text(encoding='utf-8'))
                c.execute((ROOT/'sql/016_mail_pilot.sql').read_text(encoding='utf-8'))
                c.execute('CREATE TABLE customer_candidates(id BIGINT PRIMARY KEY)')
                from scripts.migrate_sales_leads import migrate
                migrate(c,DB_CONFIG['dbname'],True)
            cls.stack.enter_context(patch('app.mail.store.get_connection',cls.connect))
            cls.stack.enter_context(patch.dict(os.environ,{'UTIDE_MAIL_ACCOUNTS_JSON':CONFIG,'UTIDE_MAIL_PILOT_USERS':'pilot-a,pilot-b'}))
        except Exception:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.stack.close()
        with psycopg.connect(**DB_CONFIG,autocommit=True) as c:
            c.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(cls.schema)))

    def test_persistence_ownership_confirmation_and_mail_replay(self):
        a=Principal('pilot-a','crm-a','A',frozenset({('mail:a@example.test','read_own'),('mail:a@example.test','write_own'),
                                                 ('ai_crm','read_own'),('ai_crm','write_own')}))
        b=Principal('pilot-b','crm-b','B',frozenset({('mail:b@example.test','read_own'),('ai_crm','read_own')}))
        store,box=MailStore(),FakeMailbox()
        with self.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM user_resource_permissions').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM agent_users').fetchone()[0],2)
        service=PilotService(store,lambda uid:a,lambda uid:(box,'Drafts'),lambda uid:'Signature')
        preview=service.handle(a,dict(action='draft',target_kind='lead',target_id=1,to='client@example.test',subject='Subject',body='Body'))
        digest=hashlib.sha256(preview['confirmation_token'].encode()).hexdigest()
        store.finish(a,'a@example.test',digest,'failed','synthetic connection failure before APPEND')
        replacement=service.handle(a,dict(action='draft',target_kind='lead',target_id=1,to='client@example.test',subject='Subject',body='Body'))
        self.assertNotEqual(preview['confirmation_token'],replacement['confirmation_token'])
        preview=replacement
        self.assertEqual(service.confirm(a,preview['confirmation_token'])['state'],'draft_created')
        self.assertEqual(service.confirm(a,preview['confirmation_token'])['state'],'draft_created')
        self.assertEqual(len(box.appended),1)
        self.assertIsNone(store.action(b,'b@example.test',hashlib.sha256(preview['confirmation_token'].encode()).hexdigest()))
        store.request_sync(a,'a@example.test',['Sent Messages'],90)
        cp=dict(folder='Sent Messages',backfill=True)
        now=datetime.now(timezone.utc)
        row=dict(uid=1,message_id='manual@example.test',logical_key='one',sender='a@example.test',
                 recipients=['client@example.test'],subject='Actually sent',body='Human edited body',refs=[],occurred_at=now,event_kind='sent')
        for _ in range(2):
            with self.connect() as c:
                persist_batch(c,a,'a@example.test',cp,[dict(row)],1,1,True,False,store)
        with self.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM customer_email_interactions WHERE actor_userid='pilot-a' AND lead_id IS NOT NULL").fetchone()[0],0)
            self.assertEqual(c.execute('SELECT email_send_count FROM lead_screening_results WHERE id=1').fetchone()[0],0)
            # Explicit manual business linkage; mailbox ingestion itself did not do this.
            c.execute("UPDATE customer_email_interactions SET lead_id=1,match_status='matched' WHERE actor_userid='pilot-a'")
            refresh_lead_states(c,a,'a@example.test')
        records=store.list_messages(a,'a@example.test')
        self.assertEqual(len(records),1)
        self.assertEqual(store.message(a,'a@example.test',records[0]['id'])['body'],'Human edited body')
        self.assertEqual(store.list_messages(b,'b@example.test'),[])
        with self.connect() as c:
            self.assertEqual(c.execute('SELECT email_send_count,next_followup_at FROM lead_screening_results WHERE id=1').fetchone(),(1,None))
            self.assertEqual(c.execute('SELECT last_uid FROM mail_pilot_sync').fetchone()[0],1)
            legacy=c.execute('''SELECT body_text,salesperson_id,ai_summary,response_status,raw_data,actor_userid
                FROM customer_email_interactions WHERE actor_userid IS NULL''').fetchone()
            self.assertEqual(legacy,('Legacy body',42,'Legacy AI summary','handled',{'keep':True},None))
            self.assertEqual(c.execute("SELECT relkind FROM pg_class WHERE oid='mail_pilot_messages'::regclass").fetchone()[0],'v')
        # A copy received before the sent copy must not remove the sent statistic.
        with self.connect() as c:
            c.execute("INSERT INTO customer_email_interactions(actor_userid,mailbox,folder,uidvalidity,uid,message_id,logical_key,direction,sender_email,recipient_emails,subject,body_text,refs,received_at,event_kind,ingest_mode,lead_id,match_status) SELECT actor_userid,mailbox,'INBOX',uidvalidity,uid,message_id,logical_key,'inbound',sender,recipients,subject,body,refs,occurred_at,'reply_unreviewed',ingest_mode,lead_id,match_status FROM mail_pilot_messages WHERE direction='sent'")
            # Force the received copy to sort first, reproducing the former query bug.
            c.execute("UPDATE customer_email_interactions SET id=-id WHERE actor_userid='pilot-a' AND direction='inbound'")
            c.execute('UPDATE lead_screening_results SET email_send_count=0 WHERE id=1')
            refresh_lead_states(c,a,'a@example.test')
            self.assertEqual(c.execute('SELECT email_send_count FROM lead_screening_results WHERE id=1').fetchone()[0],1)
        # Late sent evidence resolves a previously unmatched mailer-daemon notice.
        notice={**row,'uid':2,'message_id':'notice@example.test','logical_key':'notice','sender':'mailer-daemon@example.test',
                'recipients':['a@example.test'],'refs':['later@example.test'],'event_kind':'failure_notice','occurred_at':now+timedelta(seconds=1)}
        with self.connect() as c:
            persist_batch(c,a,'a@example.test',dict(folder='INBOX',backfill=True),[notice],1,2,True,False,store)
            c.execute("UPDATE customer_email_interactions SET message_id='later@example.test' WHERE direction='outbound'")
            reconcile_threads(c,a,'a@example.test',store)
            refresh_lead_states(c,a,'a@example.test')
            self.assertEqual(c.execute("SELECT lead_id FROM mail_pilot_messages WHERE message_id='notice@example.test'").fetchone()[0],1)
            self.assertEqual(c.execute('SELECT email_reply_status FROM lead_screening_results WHERE id=1').fetchone()[0],'failure_notice')
        # Same RFC Message-ID in a second mailbox is a separate observation, not a conflict.
        store.request_sync(b,'b@example.test',['Sent Messages'],90)
        with self.connect() as c:
            row_b={**row,'message_id':'later@example.test','sender':'b@example.test','recipients':['other@example.test']}
            persist_batch(c,b,'b@example.test',cp,[row_b],1,1,True,False,store)
        self.assertEqual(len(store.list_messages(b,'b@example.test')),1)
        self.assertEqual(store.list_messages(b,'b@example.test')[0]['lead_id'],2)
        with self.connect() as c:
            same=c.execute("SELECT id,actor_userid FROM customer_email_interactions WHERE actor_userid IS NOT NULL AND message_id='later@example.test'").fetchall()
        self.assertEqual({r[1] for r in same},{'pilot-a','pilot-b'})
        for message_pk,owner in same:
            outsider,mailbox=(b,'b@example.test') if owner=='pilot-a' else (a,'a@example.test')
            with self.assertRaises(HTTPException) as denied:
                store.message(outsider,mailbox,message_pk)
            self.assertEqual(denied.exception.status_code,404)
        # Missing RFC Message-ID stays NULL; UID identity still prevents re-import.
        no_mid={**row,'uid':3,'message_id':None,'logical_key':'missing-mid'}
        for _ in range(2):
            with self.connect() as c:
                persist_batch(c,a,'a@example.test',cp,[no_mid],1,3,True,False,store)
        with self.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM customer_email_interactions WHERE actor_userid='pilot-a' AND message_id IS NULL").fetchone()[0],1)
            self.assertEqual(c.execute("SELECT direction,sent_at,received_at FROM customer_email_interactions WHERE actor_userid='pilot-a' AND message_id IS NULL").fetchone(),('outbound',now,None))


if __name__ == '__main__': unittest.main()
