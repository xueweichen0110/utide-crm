import copy
from contextlib import contextmanager
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app.company_research import handle_company_research,run_job

JOB='11111111-1111-4111-8111-111111111111'

class MemoryStore:
    def __init__(self):self.job=None
    def start(self,actor,targets):
        if self.job:return copy.deepcopy(self.job),False
        self.job={'id':JOB,'actor_userid':actor,'state':'queued','items':[
            dict(item,id=index,state='queued',evidence=None,error='') for index,item in enumerate(targets,1)]}
        return copy.deepcopy(self.job),True
    def get(self,actor,job):
        if self.job is None or self.job['actor_userid']!=actor:raise PermissionError('not_owner')
        return copy.deepcopy(self.job)
    @contextmanager
    def lock(self,*args):yield
    def set_state(self,actor,job,state):self.get(actor,job);self.job['state']=state
    def set_item(self,actor,job,index,values):
        self.get(actor,job);self.job['items'][index-1].update(values)

class DirectCompanyResearchTests(unittest.TestCase):
    def setUp(self):self.store=MemoryStore();self.p=SimpleNamespace(userid='sales-a')
    def test_start_without_mailbox_deduplicates_and_reuses_job(self):
        request={'action':'company_start','companies':[{'company_name':' Strive Pharmacy '},{'company_name':'strive pharmacy'}]}
        scheduled=[]
        one=handle_company_research(self.p,request,store=self.store,schedule=lambda *args:scheduled.append(args))
        two=handle_company_research(self.p,request,store=self.store,schedule=lambda *args:scheduled.append(args))
        self.assertEqual(one['job_id'],two['job_id']);self.assertEqual(len(self.store.job['items']),1)
        self.assertEqual(self.store.job['items'][0]['company_name'],'Strive Pharmacy')
    def test_status_is_owner_only_and_does_not_schedule(self):
        self.store.start('sales-a',[{'company_name':'A','website':''}])
        with patch('app.company_research.schedule_job') as scheduled:
            result=handle_company_research(self.p,{'action':'company_status','job_id':JOB},store=self.store)
            scheduled.assert_not_called();self.assertEqual(result['items'][0]['company_name'],'A')
            with self.assertRaises(PermissionError):handle_company_research(SimpleNamespace(userid='b'),{'action':'company_status','job_id':JOB},store=self.store)
    def test_website_only_is_a_valid_target(self):
        handle_company_research(self.p,{'action':'company_start','companies':[{'website':'example.com/contact'}]},store=self.store,schedule=lambda *args:None)
        self.assertEqual(self.store.job['items'][0]['company_name'],'example.com')
        self.assertEqual(self.store.job['items'][0]['website'],'https://example.com/contact')
    def test_rejects_identity_or_budget_overrides_and_empty_targets(self):
        for request in [dict(action='company_start',companies=[]),dict(action='company_start',companies=[{'company_name':'A'}],actor='b'),
            dict(action='company_start',companies=[{'company_name':' '}]),dict(action='company_status',job_id=JOB,companies=[{'company_name':'A'}])]:
            with self.assertRaises(ValueError):handle_company_research(self.p,request,store=self.store)
    def test_worker_skips_completed_companies_and_isolates_failure(self):
        self.store.start('sales-a',[{'company_name':n,'website':''} for n in ['done','good','bad']])
        self.store.job['items'][0]['state']='completed'
        def research(actor,job,item,**kwargs):
            if item['input']['company_name']=='bad':raise RuntimeError('upstream')
            self.assertEqual(kwargs['task_kind'],'company')
            return {'success':True,'evidence':{'company':'good','contacts':[]},'metrics':{'elapsed_ms':10}}
        with patch('app.company_research.run_company_research',side_effect=research) as run:
            run_job('sales-a',JOB,self.store,principal_loader=lambda actor:SimpleNamespace(userid=actor))
            self.assertEqual(run.call_count,2)
        self.assertEqual(self.store.job['state'],'partial')
        self.assertEqual([r['state'] for r in self.store.job['items']],['completed','completed','failed'])

    def test_worker_waits_for_openclaw_review_instead_of_claiming_completed(self):
        self.store.start('sales-a',[{'company_name':'Olympia','website':''}])
        with patch('app.company_research.run_company_research',return_value={'success':True,'awaiting_review':True,
                'evidence':{'review_packet':{'round':1,'documents':[]}}}):
            run_job('sales-a',JOB,self.store,principal_loader=lambda actor:SimpleNamespace(userid=actor))
        self.assertEqual(self.store.job['state'],'running')
        self.assertEqual(self.store.job['items'][0]['state'],'awaiting_review')

    def test_company_step_uses_owned_targets_and_schedules_the_same_worker(self):
        self.store.start('sales-a',[{'company_name':'Olympia','website':''}])
        self.store.job['items'][0]['state']='awaiting_review'
        with patch('app.company_research.review_company_research',return_value={'success':True,'queued':True,'evidence':{}}) as review:
            scheduled=[]
            result=handle_company_research(self.p,{'action':'company_step','job_id':JOB,
                'steps':[{'item_id':1,'round':1,'assessment':{}}]},store=self.store,schedule=lambda *args:scheduled.append(args))
            self.assertEqual(review.call_args.args[2]['input']['company_name'],'Olympia')
            self.assertEqual(self.store.job['items'][0]['state'],'queued')
            self.assertEqual(len(scheduled),1)

    def test_owned_batch_uses_same_company_start_and_retains_research_purpose(self):
        from unittest.mock import MagicMock
        service=MagicMock();service.authorize.return_value='own@example.test'
        service.store.get.return_value={'items':[{'id':7,'input':{'company_name':'Olympia',
            'business_purpose':'销售多肽原料','target_roles':['采购']}}]}
        handle_company_research(self.p,{'action':'company_start','batch_id':JOB},store=self.store,
            batch_service=service,schedule=lambda *args:None)
        self.assertEqual(self.store.job['items'][0]['business_purpose'],'销售多肽原料')
        self.assertEqual(self.store.job['items'][0]['origin_batch_id'],JOB)
        service.store.get.assert_called_once_with('sales-a','own@example.test',JOB)

    def test_followup_arriving_before_old_worker_cleanup_is_rescheduled(self):
        from app.company_research import schedule_job
        queue=[];runs=[]
        def work(*args):
            runs.append(1)
            if len(runs)==1:schedule_job('sales-a','race-test',self.store)
        with patch('app.company_research.JOB_POOL.submit',side_effect=lambda fn:queue.append(fn)),patch('app.company_research.run_job',side_effect=work):
            schedule_job('sales-a','race-test',self.store)
            queue[0]()
            self.assertEqual(len(queue),2)
            queue[1]()
            self.assertEqual(len(runs),2)

    def test_one_stale_review_does_not_lose_valid_sibling_followups(self):
        self.store.start('sales-a',[{'company_name':name,'website':''} for name in ('A','B')])
        for row in self.store.job['items']:row['state']='awaiting_review'
        def review(actor,job,item,*args):
            if item['id']==2:raise ValueError('stale')
            return {'success':True,'queued':True,'evidence':{}}
        with patch('app.company_research.review_company_research',side_effect=review):
            scheduled=[]
            result=handle_company_research(self.p,{'action':'company_step','job_id':JOB,'steps':[
                {'item_id':1,'round':1,'assessment':{}},{'item_id':2,'round':1,'assessment':{}}]},
                store=self.store,schedule=lambda *args:scheduled.append(args))
            self.assertEqual(result['errors'][0]['item_id'],2)
            self.assertEqual(self.store.job['items'][0]['state'],'queued')
            self.assertEqual(len(scheduled),1)
