"""Research entry resolves scope from the authorized batch, never model identity."""
import unittest
from types import SimpleNamespace
from contextlib import contextmanager
import copy
import threading
import time
from unittest.mock import MagicMock,patch
from app.mail.research import handle_research,run_scoped_research,compose_company_query,_run_batch

BID='11111111-1111-4111-8111-111111111111'


class ResearchScopeTests(unittest.TestCase):
    def setUp(self):
        self.p=SimpleNamespace(userid='actor-a')
        self.service=MagicMock()
        self.service.authorize.return_value='own@example.test'
        self.service.store.get.return_value={'id':BID,'items':[{'id':7,'input':{'company_name':'Actual Company'}}]}

    def test_scope_is_loaded_from_owned_batch_before_networking(self):
        with patch('app.mail.research.run_scoped_research',return_value={'success':True}) as run:
            handle_research(self.p,{'action':'search','batch_id':BID,'item_id':7,'query':'contact'},self.service)
            self.service.store.get.assert_called_once_with('actor-a','own@example.test',BID)
            self.assertEqual(run.call_args.args[:3],('actor-a',BID,self.service.store.get.return_value['items'][0]))

    def test_wrong_company_and_model_scope_never_execute(self):
        with patch('app.mail.research.run_scoped_research') as run:
            for extra in ({'item_id':8},{'actor':'other'},{'company':'invented'},{'task':'reset-budget'}):
                with self.assertRaises(ValueError):
                    handle_research(self.p,dict(action='search',batch_id=BID,item_id=7,query='contact',**{k:v for k,v in extra.items() if k!='item_id'}) if 'item_id' not in extra else dict(action='search',batch_id=BID,item_id=8),self.service)
            run.assert_not_called()

    def test_permission_failure_precedes_batch_lookup(self):
        self.service.authorize.side_effect=PermissionError('denied')
        with patch('app.mail.research.run_scoped_research') as run:
            with self.assertRaises(PermissionError):handle_research(self.p,{'action':'summary','batch_id':BID,'item_id':7},self.service)
            self.service.store.get.assert_not_called();run.assert_not_called()

    def test_metrics_measure_time_and_size_without_logging_query_or_identity(self):
        with patch('app.mail.research.subprocess.run',return_value=SimpleNamespace(stdout='{"success":true,"used":1,"limit":2}')), \
             patch('app.mail.research.time.monotonic',side_effect=[100,100.123]), \
             self.assertLogs('utide.mail.research',level='INFO') as logs:
            result=run_scoped_research('private-actor',BID,{'id':7,'input':{'company_name':'Company'}},'search','PRIVATE_QUERY')
        self.assertEqual(result['metrics']['elapsed_ms'],123)
        self.assertGreater(result['metrics']['result_chars'],0)
        self.assertNotIn('PRIVATE_QUERY',''.join(logs.output))
        self.assertNotIn('private-actor',''.join(logs.output))

    def test_company_name_is_added_only_when_not_already_in_query(self):
        self.assertEqual(compose_company_query('EcoPharmPlus','EcoPharmPlus official contact'),'EcoPharmPlus official contact')
        self.assertEqual(compose_company_query('EcoPharmPlus','official website'),'EcoPharmPlus official website')

    def test_batch_start_is_owner_scoped_idempotent_and_resumable(self):
        with patch('app.company_research.handle_company_research',return_value={'job_id':'job-a'}) as unified:
            result=handle_research(self.p,{'action':'batch_start','batch_id':BID},self.service)
            self.assertEqual(result['job_id'],'job-a')
            self.assertEqual(unified.call_args.args[1],{'action':'company_start','batch_id':BID})
            self.assertIs(unified.call_args.kwargs['batch_service'],self.service)

    def test_batch_status_is_paginated_and_does_not_start_a_job(self):
        store=MagicMock()
        store.get.return_value={'id':'job-a','batch_id':BID,'state':'running','items':[
            {'id':1,'row_number':2,'company_name':'A','state':'completed','evidence':{},'error':''},
            {'id':2,'row_number':3,'company_name':'B','state':'queued','evidence':None,'error':''}]}
        with patch('app.company_research.CompanyResearchStore.find_batch',return_value=None):
            result=handle_research(self.p,{'action':'batch_status','batch_id':BID,'limit':1},self.service,store)
        self.assertEqual(len(result['items']),1)
        self.assertEqual(result['next_offset'],1)
        store.start_or_get.assert_not_called()

    def test_batch_status_reads_the_unified_company_job(self):
        with patch('app.company_research.CompanyResearchStore') as factory,patch('app.company_research.handle_company_research',return_value={'job_id':BID}) as status:
            factory.return_value.find_batch.return_value={'id':BID}
            result=handle_research(self.p,{'action':'batch_status','batch_id':BID},self.service)
            self.assertEqual(result['job_id'],BID)
            self.assertEqual(status.call_args.args[1]['action'],'company_status')

    def test_reviewed_batch_findings_are_used_for_later_mail_without_raw_pages(self):
        from app.mail.research import unified_batch_evidence
        from pathlib import Path
        import tempfile
        import hashlib
        with tempfile.TemporaryDirectory() as folder,patch('app.mail.research.ROOT',Path(folder)),patch('app.company_research.CompanyResearchStore') as factory:
            (Path(folder)/'.private/mail_research'/hashlib.sha256(b'actor-a').hexdigest()[:32]).mkdir(parents=True)
            row={'company_name':'Actual Company','origin_batch_id':BID,'state':'completed',
                'evidence':{'people':[{'name':'Jane Smith'}],'research':{'unused':'metadata'}}}
            factory.return_value.find_batch.return_value={'items':[row]}
            result=unified_batch_evidence('actor-a',BID,{'input':{'company_name':'Actual Company'}})
            self.assertEqual(result,{'people':[{'name':'Jane Smith'}]})
            row['state']='awaiting_review'
            with self.assertRaises(ValueError):unified_batch_evidence('actor-a',BID,{'input':{'company_name':'Actual Company'}})

    def test_batch_worker_caps_company_parallelism_deduplicates_and_isolates_failure(self):
        class MemoryStore:
            def __init__(self):
                self.job={'id':'job','batch_id':BID,'state':'queued','items':[
                    {'id':1,'row_number':2,'company_name':'Acme','website':'https://acme.test','state':'queued'},
                    {'id':2,'row_number':3,'company_name':' ACME ','website':'https://www.acme.test','state':'queued'},
                    {'id':3,'row_number':4,'company_name':'Beta','website':'','state':'queued'},
                    {'id':4,'row_number':5,'company_name':'Broken','website':'','state':'queued'},
                    {'id':5,'row_number':6,'company_name':'Gamma','website':'','state':'queued'},
                ]}
            @contextmanager
            def lock(self,*args):yield
            def get(self,*args):return copy.deepcopy(self.job)
            def set_job(self,*args):self.job['state']=args[-1]
            def set_item(self,_actor,_address,_bid,item_id,state,evidence=None,error=''):
                next(row for row in self.job['items'] if row['id']==item_id).update(state=state,evidence=evidence,error=error)
        store=MemoryStore();active=maximum=calls=0;gate=threading.Lock()
        class Service:
            pilot=SimpleNamespace(principal_loader=lambda _actor:SimpleNamespace(userid='actor-a'))
            @staticmethod
            def authorize(_p,_write):return 'own@example.test'
        def research(_actor,_bid,item):
            nonlocal active,maximum,calls
            with gate:active+=1;calls+=1;maximum=max(maximum,active)
            time.sleep(.03)
            with gate:active-=1
            if item['input']['company_name']=='Broken':return {'success':False,'error':'search_failed'}
            return {'success':True,'evidence':{'company':item['input']['company_name']}}
        with patch('app.mail.research.run_scoped_batch_research',side_effect=research):
            _run_batch('actor-a','own@example.test',BID,Service(),store)
        self.assertEqual(maximum,3)
        self.assertEqual(calls,4)
        self.assertEqual(store.job['state'],'partial')
        self.assertEqual([r['state'] for r in store.job['items']],['completed','completed','completed','failed','completed'])
        self.assertEqual(store.job['items'][0]['evidence'],store.job['items'][1]['evidence'])
