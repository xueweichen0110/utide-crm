"""Explicit isolated-schema integration; never connects without opt-in *_test/*_dev."""
import unittest
import uuid
from psycopg.types.json import Jsonb
from unittest.mock import patch
from app.db import DB_CONFIG
from app.leads.service import LeadService
from app.leads.store import LeadStore
from app.mail.batch_store import BatchStore
from app.mail.batch import BatchService
from app.mail.pilot import PilotService
from app.mail.store import MailStore
from app.mail.research_store import ResearchStore
from scripts.migrate_mail_batches import migrate
from scripts.migrate_mail_research import migrate as migrate_research
from tests import test_sales_leads_postgres as lead_fixture
from tests.test_mail_pilot import FakeMailbox
from tests.test_mail_batch import Inline
from tests.test_mail_batch_xlsx import workbook


class BatchPostgres(lead_fixture.SalesLeadsPostgres):
    def test_saved_draft_lineage_and_conditional_batch_relink(self):
        actor='pilot-a';mailbox='a@example.test';store=MailStore()
        ids=[uuid.uuid4() for _ in range(3)]
        with self.connect() as conn:
            for index,action_id in enumerate(ids):
                payload={'subject':'Version '+str(index),'body':'Body '+str(index),'to':''}
                if index:payload['edit_id']=str(ids[index-1])
                conn.execute('''INSERT INTO mail_pilot_actions
                    (id,actor_userid,mailbox,token_hash,dedupe_hash,payload,target_hash,expires_at,state,result)
                    VALUES(%s,%s,%s,%s,%s,%s,'synthetic',NOW()+INTERVAL '10 minutes',%s,%s)''',
                    (action_id,actor,mailbox,str(action_id),str(action_id),Jsonb(payload),
                     'draft_created' if index==2 else 'cancelled','receipt' if index==2 else 'replaced'))
        link=store.draft_links(actor,mailbox,[str(ids[0])])[str(ids[0])]
        self.assertEqual(link['id'],str(ids[2]));self.assertEqual(link['depth'],2)
        self.assertEqual(link['payload']['body'],'Body 2')
        self.assertEqual(store.draft_links('pilot-b','b@example.test',[str(ids[0])])[str(ids[0])]['state'],'missing')
        batches=BatchStore()
        bid=batches.create(actor,mailbox,'synthetic.xlsx',{'sheet':'Sheet1','file_hash':str(uuid.uuid4()),
            'rows':[{'row_number':2,'input':{'company_name':'One','email':''},'state':'ready','error':''}]})
        item=batches.get(actor,mailbox,bid)['items'][0]
        batches.set_item(actor,mailbox,bid,item['id'],action_id=str(ids[0]),state='draft_created')
        batches.link_saved(actor,mailbox,bid,item['id'],1,str(ids[0]),str(ids[2]),'Version 2','Body 2',1)
        linked=batches.get(actor,mailbox,bid)['items'][0]
        self.assertEqual(str(linked['action_id']),str(ids[2]));self.assertEqual(linked['version'],3)
        with self.assertRaises(ValueError):
            batches.link_saved(actor,mailbox,bid,item['id'],1,str(ids[0]),str(ids[2]),'Wrong','Wrong',1)
        self.assertEqual(batches.get(actor,mailbox,bid)['items'][0]['body'],'Body 2')

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with cls.connect() as conn:
            assert migrate(conn,DB_CONFIG['dbname'])['state']=='preview'
            assert migrate(conn,DB_CONFIG['dbname'],True)['state']=='applied'
            assert migrate(conn,DB_CONFIG['dbname'],True)['state']=='already_applied'
            assert migrate_research(conn,DB_CONFIG['dbname'])['state']=='preview'
            assert migrate_research(conn,DB_CONFIG['dbname'],True)['state']=='applied'
            assert migrate_research(conn,DB_CONFIG['dbname'],True)['state']=='already_applied'
        cls.stack.enter_context(patch('app.mail.batch_store.get_connection',cls.connect))
        cls.stack.enter_context(patch('app.mail.batch_preview.get_connection',cls.connect))
        cls.stack.enter_context(patch('app.mail.research_store.get_connection',cls.connect))

    def setUp(self):
        super().setUp()
        with self.connect() as conn:
            conn.execute('TRUNCATE mail_research_job_items,mail_research_jobs,mail_batch_items,mail_batches RESTART IDENTITY CASCADE')

    def test_upload_checks_existing_other_owner_without_exposing_customer_details(self):
        from app.mail.batch_preview import customer_conflicts
        with self.connect() as conn:
            conn.execute("INSERT INTO customers(customer_name,salesperson_userid,salesperson_name,source) VALUES('Existing','crm-b','张三','private-source')")
        result=customer_conflicts(self.principal(),[{'row_number':4,'input':{'company_name':'Existing','email':''}}])
        self.assertEqual(result,{4:['张三']})

    def test_fuzzy_customer_lookup_is_separate_from_exact_conflicts(self):
        from app.mail.batch_preview import customer_conflicts,customer_suspicions
        with self.connect() as conn:
            conn.execute("INSERT INTO customers(customer_name,salesperson_userid,salesperson_name) VALUES('ABC Pharmaceutical Ltd','crm-b','张三')")
        rows=[{'row_number':4,'input':{'company_name':'ABC Pharma','email':'new@example.test'}}]
        self.assertEqual(customer_conflicts(self.principal(),rows),{})
        self.assertEqual(customer_suspicions(self.principal(),rows),{4:['张三']})

    def test_fullwidth_database_company_is_a_fuzzy_candidate_for_ascii_input(self):
        from app.mail.batch_preview import customer_suspicions
        with self.connect() as conn:
            conn.execute("INSERT INTO customers(customer_name,salesperson_userid,salesperson_name) VALUES('ＡＢＣ Pharmaceutical Ltd','crm-b','张三')")
        rows=[{'row_number':4,'input':{'company_name':'ABC Pharma','email':''}}]
        self.assertEqual(customer_suspicions(self.principal(),rows),{4:['张三']})

    def test_batch_two_contacts_persisted_confirmed_once(self):
        p=self.principal()
        box=FakeMailbox()
        pilot=PilotService(MailStore(),lambda uid:p,lambda uid:(box,'Drafts'),lambda uid:'Signature')
        service=BatchService(BatchStore(),pilot,LeadService(LeadStore()).handle,
            lambda row:dict(subject='Samples',body='Hello',facts_version='fixture-v1'),lambda uid:'binding',Inline())
        content=workbook([['company','email'],['Acme','first@acme.test'],['Acme','second@acme.test']])
        bid=service.upload(p,'sample.xlsx',content)['batch_id']
        batch=service.store.get(p.userid,'a@example.test',bid)
        ids=[r['id'] for r in batch['items']]
        service.handle(p,dict(action='generate',batch_id=bid,item_ids=ids))
        ready=service.store.get(p.userid,'a@example.test',bid)
        self.assertEqual([r['state'] for r in ready['items']],['suggested','suggested'])
        preview=service.handle(p,dict(action='review',batch_id=bid,items=[dict(id=i,version=1) for i in ids]))
        service.confirm(p,preview['confirmation_token'])
        self.assertEqual(len(box.appended),2)
        service.confirm(p,preview['confirmation_token'])
        self.assertEqual(len(box.appended),2)
        self.assertEqual(service.upload(p,'sample.xlsx',content)['batch_id'],bid)
        with self.assertRaises(Exception): service.store.get('pilot-b','b@example.test',bid)

    def test_research_job_persists_progress_and_is_scoped_to_owner(self):
        store=BatchStore();research=ResearchStore();p=self.principal()
        preview={'sheet':'Sheet1','file_hash':'research-fixture','rows':[{'row_number':2,
            'input':{'company_name':'Overseas Pharma','website':'https://overseas.example'},'state':'ready','error':''}]}
        bid=store.create(p.userid,'a@example.test','research.xlsx',preview)
        batch=store.get(p.userid,'a@example.test',bid)
        job,created=research.start_or_get(p.userid,'a@example.test',batch)
        self.assertTrue(created)
        self.assertEqual(job['state'],'queued')
        research.set_job(p.userid,'a@example.test',bid,'running')
        research.set_item(p.userid,'a@example.test',bid,batch['items'][0]['id'],'completed',
            evidence={'evidence':{'sources':['https://overseas.example/contact']}},error='')
        same,created=research.start_or_get(p.userid,'a@example.test',batch)
        self.assertFalse(created)
        self.assertEqual(same['id'],job['id'])
        status=research.get(p.userid,'a@example.test',bid)
        self.assertEqual(status['items'][0]['state'],'completed')
        self.assertEqual(status['items'][0]['evidence']['evidence']['sources'],['https://overseas.example/contact'])
        with self.assertRaises(Exception):research.get('pilot-b','b@example.test',bid)


if __name__=='__main__': unittest.main()
