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
