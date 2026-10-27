"""Opt-in disposable schema only; uses synthetic CRM and mail, never IMAP."""
import os
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch

import psycopg
from psycopg import sql
from fastapi import HTTPException
from app.db import DB_CONFIG
from app.access_control import Principal
from app.leads.service import LeadService
from app.leads.store import LeadStore
from app.mail.store import MailStore
from app.mail.pilot import PilotService
from app.mail.sync import persist_batch
from scripts.migrate_sales_leads import migrate
from test_mail_pilot import CONFIG,FakeMailbox

ROOT=Path(__file__).resolve().parents[1]


class SalesLeadsPostgres(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv('UTIDE_ALLOW_DB_TESTS')!='1' or not (DB_CONFIG.get('dbname') or '').endswith(('_test','_dev')):
            raise unittest.SkipTest('Requires explicit opt-in and dedicated *_test/*_dev DB')
        cls.schema='sales_lead_test_'+secrets.token_hex(6)
        cls.stack=ExitStack()
        cls.connect=staticmethod(lambda:psycopg.connect(**DB_CONFIG,options=f'-c search_path={cls.schema},pg_catalog'))
        with psycopg.connect(**DB_CONFIG,autocommit=True) as c:
            c.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(cls.schema)))
        try:
            with cls.connect() as c:
                c.execute('''CREATE TABLE agent_users(wecom_userid TEXT PRIMARY KEY);
                    INSERT INTO agent_users VALUES('pilot-a'),('pilot-b');
                    CREATE TABLE customers(id BIGSERIAL PRIMARY KEY,customer_name VARCHAR(255) NOT NULL,
                        salesperson_userid TEXT,status TEXT,source VARCHAR(100),salesperson_name TEXT,sync_status TEXT,db_customer_code TEXT UNIQUE);
                    CREATE TABLE contacts(id BIGSERIAL PRIMARY KEY,customer_id BIGINT NOT NULL REFERENCES customers(id),
                        contact_name VARCHAR(255) NOT NULL,email VARCHAR(255),salesperson_userid TEXT,salesperson_name TEXT,sync_status TEXT,db_contact_code TEXT UNIQUE);
                    CREATE TABLE customer_candidates(id BIGSERIAL PRIMARY KEY,customer_name TEXT,crm_customer_id BIGINT);
                    CREATE TABLE lead_screening_results(id BIGSERIAL PRIMARY KEY,company_name TEXT,contact_email TEXT,
                        outreach_owner_userid TEXT,do_not_contact BOOLEAN DEFAULT FALSE,email_send_count INTEGER DEFAULT 0,contacted_at TIMESTAMPTZ);
                    CREATE TABLE outreach_email_events(id BIGSERIAL PRIMARY KEY,lead_id BIGINT NOT NULL REFERENCES lead_screening_results(id),
                        mailbox TEXT,message_id TEXT,event_kind TEXT,occurred_at TIMESTAMPTZ,UNIQUE(mailbox,message_id,lead_id));''')
                c.commit()
                for file in ('sql/015_resource_permissions_schema_only.sql','dev/customer_email_interactions.sql','sql/016_mail_pilot.sql'):
                    c.execute((ROOT/file).read_text(encoding='utf-8'))
                self_report=migrate(c,DB_CONFIG['dbname'],False)
                if self_report['state']!='preview':raise AssertionError(self_report)
                migrate(c,DB_CONFIG['dbname'],True)
                if migrate(c,DB_CONFIG['dbname'],True)['state']!='already_applied':raise AssertionError('not idempotent')
            for module in ('app.leads.store','app.mail.store'):
                cls.stack.enter_context(patch(module+'.get_connection',cls.connect))
            cls.stack.enter_context(patch.dict(os.environ,{'UTIDE_MAIL_ACCOUNTS_JSON':CONFIG,'UTIDE_MAIL_PILOT_USERS':'pilot-a,pilot-b'}))
        except Exception:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.stack.close()
        with psycopg.connect(**DB_CONFIG,autocommit=True) as c:
            c.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(cls.schema)))

    def principal(self,actor='pilot-a',owner='crm-a'):
        return Principal(actor,owner,'A',frozenset({('crm','read_own'),('crm','write_own'),('ai_crm','read_own'),
                                                   ('mail:a@example.test','read_own'),('mail:a@example.test','write_own')}))

    def setUp(self):
        with self.connect() as c:
            self.assertEqual(c.execute('SELECT current_schema()').fetchone()[0],self.schema)
            c.execute('''TRUNCATE mail_pilot_actions,mail_pilot_sync,customer_email_interactions,
                outreach_email_events,lead_conversions,lead_contacts,leads,contacts,customers,
                customer_candidates,lead_screening_results RESTART IDENTITY CASCADE''')

    def test_registration_mail_conversion_and_current_ownership(self):
        p=self.principal()
        lead_service=LeadService(LeadStore(),lambda uid:p)
        request=dict(action='ensure',company_name='Alpha Labs',contact_name='Buyer',email='buyer@alpha.test',source='Synthetic supplied data '+('x'*500))
        result=lead_service.handle(p,request)
        self.assertEqual(result['business_stage'],'lead_ready')
        target=result['target_id']
        self.assertEqual(lead_service.handle(p,request)['target_id'],target)
        other=lead_service.handle(self.principal('pilot-b','crm-b'),request)
        self.assertEqual(other['business_stage'],'needs_review')
        self.assertNotIn('target_id',other)
        store=MailStore()
        box=FakeMailbox()
        mail=PilotService(store,lambda uid:p,lambda uid:(box,'Drafts'),lambda uid:'Signature')
        preview=mail.handle(p,dict(action='draft',target_kind='business_lead',target_id=target,to=request['email'],subject='Hello',body='Human reviewed text'))
        self.assertEqual(mail.confirm(p,preview['confirmation_token'])['state'],'draft_created')
        now=datetime.now(timezone.utc)
        sent=dict(uid=1,message_id='sent@alpha.test',logical_key='sent-one',sender='a@example.test',recipients=[request['email']],
                  subject='Actual',body='Human edited sent body',refs=[],occurred_at=now,event_kind='sent')
        store.request_sync(p,'a@example.test',['Sent Messages','INBOX'],90)
        for _ in range(2):
            with self.connect() as c: persist_batch(c,p,'a@example.test',dict(folder='Sent Messages',backfill=True),[dict(sent)],1,1,True,False,store)
        incoming={**sent,'message_id':'reply@alpha.test','logical_key':'reply-one','sender':request['email'],'recipients':['a@example.test'],
                  'body':'Interested in your peptides','refs':[sent['message_id']],'occurred_at':now+timedelta(seconds=2),'event_kind':'reply_unreviewed'}
        with self.connect() as c: persist_batch(c,p,'a@example.test',dict(folder='INBOX',backfill=False),[incoming],1,1,True,False,store)
        messages=store.list_messages(p,'a@example.test')
        self.assertEqual(len(messages),2)
        self.assertEqual({r['business_lead_id'] for r in messages},{None})
        # Sales explicitly associates existing mail evidence, not the ingestion worker.
        with self.connect() as c:
            c.execute("UPDATE customer_email_interactions SET business_lead_id=%s,match_status='matched' WHERE actor_userid=%s",(target,p.userid))
        conversion=lead_service.handle(p,dict(action='convert',lead_id=target,reason='Confirmed sample demand'))
        converted=lead_service.confirm(p,conversion['confirmation_token'])
        customer=converted['data']['customer_id']
        with self.assertRaises(ValueError):
            mail.handle(p,dict(action='draft',target_kind='customer',target_id=customer,to=request['email'],subject='New first touch',body='Do not repeat'))
        self.assertEqual(lead_service.confirm(p,conversion['confirmation_token'])['data']['customer_id'],customer)
        self.assertEqual(lead_service.handle(p,request)['business_stage'],'customer_ready')
        reply=next(r for r in messages if r['direction']=='received')
        payload=dict(target_kind='customer',target_id=customer,to=request['email'],reply_id=reply['id'])
        mail.validate_target(p,payload)
        with self.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM customers').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM outreach_email_events').fetchone()[0],0)
            c.execute('UPDATE customers SET salesperson_userid=%s WHERE id=%s',('crm-b',customer))
        self.assertEqual(len(store.list_messages(p,'a@example.test')),2)
        with self.assertRaises(HTTPException):store.target_snapshot(p,'business_lead',target)

    def test_unknown_history_and_same_domain_other_company_block_registration(self):
        p=self.principal()
        service=LeadService(LeadStore(),lambda uid:p)
        base=dict(action='ensure',company_name='Separate Company',email='someone@unknown.test',source='synthetic')
        with self.connect() as c:
            c.execute("INSERT INTO customer_email_interactions(message_id,mailbox,direction,sender_email) VALUES('old','legacy','inbound','someone@unknown.test')")
        self.assertEqual(service.handle(p,base)['business_stage'],'needs_review')
        first={**base,'company_name':'Domain Company','email':'first@shared.test'}
        self.assertEqual(service.handle(p,first)['business_stage'],'lead_ready')
        # Lead domain itself is evidence only when explicitly provided; a customer contact
        # domain is a conservative conflict signal regardless of another contact's mailbox.
        with self.connect() as c:
            cid=c.execute("INSERT INTO customers(customer_name,salesperson_userid) VALUES('Other Enterprise','crm-b') RETURNING id").fetchone()[0]
            c.execute("INSERT INTO contacts(customer_id,contact_name,email) VALUES(%s,'Other','other@business.test')",(cid,))
        self.assertEqual(service.handle(p,{**base,'email':'new@business.test'})['business_stage'],'needs_review')

    def test_concurrent_registration_serializes_and_confirmation_detects_changes(self):
        p=self.principal()
        service=LeadService(LeadStore(),lambda uid:p)
        request=dict(action='ensure',company_name='Concurrent Labs',email='buyer@concurrent.test',source='synthetic')
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:service.handle(p,request),range(2)))
        self.assertEqual(results[0]['target_id'],results[1]['target_id'])
        target=results[0]['target_id']
        preview=service.handle(p,dict(action='convert',lead_id=target,reason='明确需求'))
        with self.connect() as c:c.execute('UPDATE leads SET do_not_contact=TRUE WHERE id=%s',(target,))
        with self.assertRaises(ValueError):service.confirm(p,preview['confirmation_token'])
        with self.connect() as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM customers').fetchone()[0],0)

    def test_two_contacts_same_company_domain_reuse_one_lead(self):
        p=self.principal()
        service=LeadService(LeadStore(),lambda uid:p)
        first=dict(action='ensure',company_name='Contact Labs',email='alice@contacts.test',source='synthetic')
        one=service.handle(p,first)
        two=service.handle(p,{**first,'email':'bob@contacts.test'})
        self.assertEqual(two['business_stage'],'lead_ready')
        self.assertEqual(one['target_id'],two['target_id'])
        other=service.handle(p,{**first,'company_name':'Other Legal Entity','email':'third@contacts.test'})
        self.assertEqual(other['business_stage'],'needs_review')
        with self.connect() as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM lead_contacts').fetchone()[0],2)

    def test_failed_customer_write_rolls_back_and_wrong_migration_hash_stops(self):
        p=self.principal()
        service=LeadService(LeadStore(),lambda uid:p)
        request=dict(action='ensure',company_name='Rollback Labs',email='buyer@rollback.test',source='synthetic')
        target=service.handle(p,request)['target_id']
        preview=service.handle(p,dict(action='convert',lead_id=target,reason='明确需求'))
        with self.connect() as c:
            c.execute("ALTER TABLE contacts ADD CONSTRAINT reject_synthetic CHECK(email<>'buyer@rollback.test')")
        try:
            with self.assertRaises(psycopg.errors.CheckViolation):service.confirm(p,preview['confirmation_token'])
            with self.connect() as c:
                self.assertEqual(c.execute('SELECT COUNT(*) FROM customers').fetchone()[0],0)
                self.assertEqual(c.execute('SELECT state FROM lead_conversions WHERE lead_id=%s',(target,)).fetchone()[0],'pending')
        finally:
            with self.connect() as c:c.execute('ALTER TABLE contacts DROP CONSTRAINT reject_synthetic')
        with self.connect() as c:
            c.execute("UPDATE utide_mail_schema_versions SET checksum='tampered'")
            try:
                with self.assertRaises(ValueError):migrate(c,DB_CONFIG['dbname'],True)
            finally:
                c.rollback()


if __name__=='__main__':unittest.main()
