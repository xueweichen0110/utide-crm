import copy
import hashlib
import unittest
from contextlib import contextmanager
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from fastapi import HTTPException
from app.access_control import Principal
from app.mail.pilot import PilotService
from tests.test_mail_pilot import FakeStore,FakeMailbox,CONFIG
from tests.test_mail_batch_xlsx import workbook


class MemoryBatches:
    def __init__(self): self.batches={}
    @contextmanager
    def lock(self,*args,**kwargs): yield
    def find_by_file(self,actor,mailbox,file_hash,sheet=None):
        return next((b['id'] for b in self.batches.values()
            if b['actor_userid']==actor and b['mailbox']==mailbox and b['file_hash']==file_hash
            and (sheet is None or b.get('sheet')==sheet)),None)
    def create(self,actor,mailbox,filename,preview):
        for b in self.batches.values():
            if (b['actor_userid'],b['mailbox'],b['file_hash'],b.get('sheet'))==(actor,mailbox,preview['file_hash'],preview['sheet']): return b['id']
        key=str(len(self.batches)+1)
        self.batches[key]=dict(id=key,actor_userid=actor,mailbox=mailbox,state='preview',snapshot=None,confirmation=None,
            sheet=preview['sheet'],file_hash=preview['file_hash'],items=[dict(r,id=i,version=1,subject='',body='',action_id=None,target_id=None) for i,r in enumerate(preview['rows'],1)])
        return key
    def get(self,actor,mailbox,bid):
        b=self.batches[bid]
        if (b['actor_userid'],b['mailbox'])!=(actor,mailbox): raise HTTPException(404)
        return copy.deepcopy(b)
    def set_batch(self,actor,mailbox,bid,state,snapshot=None,confirmation=None,binding_hash=None):
        self.get(actor,mailbox,bid)
        self.batches[bid].update(state=state,snapshot=snapshot,confirmation=confirmation,binding_hash=binding_hash,
            expires_at=datetime.now(timezone.utc)+timedelta(minutes=10) if state=='review' else self.batches[bid].get('expires_at'))
    def set_item(self,actor,mailbox,bid,iid,**values):
        self.get(actor,mailbox,bid)
        next(i for i in self.batches[bid]['items'] if i['id']==iid).update(values)
    def edit(self,actor,mailbox,bid,iid,version,subject,body,exclude=False):
        b=self.batches[bid]
        i=next(i for i in b['items'] if i['id']==iid)
        if i['version']!=version: raise ValueError('version')
        if i['state'] not in ('ready','suggested','excluded','failed'): raise ValueError('state')
        i.update(subject=subject,body=body,state='excluded' if exclude else 'suggested',version=version+1,action_id=None)
        b.update(state='ready',confirmation=None,snapshot=None)
    def claim_confirmation(self,actor,mailbox,digest):
        for b in self.batches.values():
            if (b['actor_userid'],b['mailbox'],b['confirmation'],b['state'])==(actor,mailbox,digest,'review') and b['expires_at']>datetime.now(timezone.utc):
                b['state']='saving'
                return copy.deepcopy(b)
        return None
    def find_confirmation(self,actor,mailbox,digest):
        return next((copy.deepcopy(b) for b in self.batches.values() if (b['actor_userid'],b['mailbox'],b['confirmation'])==(actor,mailbox,digest)),None)


class Inline:
    def submit(self,fn,*args): fn(*args)


class BatchTests(unittest.TestCase):
    def test_interrupted_legacy_done_batch_can_resume_without_duplicate_drafts(self):
        bid=self.service.upload(self.p,'sample.xlsx',self.preview)['batch_id']
        self.service.handle(self.p,dict(action='generate',batch_id=bid,item_ids=[1]))
        self.service.handle(self.p,dict(action='review',batch_id=bid,items=[dict(id=1,version=1)]),
                            grant={'intent':'save','task':'original:'+bid})
        batch=self.store.batches[bid]
        saved_count=len(self.box.appended)
        # A pre-execution interruption in an old release could mark the batch done.
        batch['items'][0].update(state='failed',action_id=None)
        batch['state']='done'
        self.service.handle(self.p,dict(action='resume',batch_id=bid))
        self.assertEqual(len(self.box.appended),saved_count)
        self.assertEqual(batch['state'],'done')

    def test_current_agent_can_submit_single_body_to_ungenerated_batch_row(self):
        bid=self.service.upload(self.p,'sample.xlsx',self.preview)['batch_id']
        self.service.generator=lambda *args: self.fail('No second model call')
        self.service.handle(self.p,dict(action='edit',batch_id=bid,item_id=1,version=1,subject='Samples',body='Hello Acme'))
        self.service.handle(self.p,dict(action='review',batch_id=bid,items=[dict(id=1,version=2)]),
            grant={'intent':'save','task':'task:'+bid})
        self.assertEqual(len(self.box.appended),1)
        self.assertEqual(self.store.batches[bid]['items'][0]['state'],'draft_created')
    def test_hundred_drafts_generate_and_save_in_ten_groups_without_duplicates(self):
        data=workbook([['company','email']]+[[f'Company {i}',f'client{i}@example.test'] for i in range(1,101)])
        bid=self.service.upload(self.p,'hundred.xlsx',data)['batch_id']
        self.service.handle(self.p,dict(action='generate',batch_id=bid,item_ids=list(range(1,101))))
        self.assertEqual(sum(r['state']=='suggested' for r in self.store.batches[bid]['items']),100)
        for start in range(1,101,10):
            self.service.handle(self.p,dict(action='review',batch_id=bid,
                items=[dict(id=i,version=1) for i in range(start,start+10)]),grant={'intent':'save','task':'original:'+bid})
        self.assertEqual(len(self.box.appended),100)
        self.assertEqual(sum(r['state']=='draft_created' for r in self.store.batches[bid]['items']),100)
        with self.assertRaises(ValueError):self.service.handle(self.p,dict(action='resume',batch_id=bid))
        self.assertEqual(len(self.box.appended),100)

    def test_definite_item_failure_continues_other_drafts(self):
        self.preview=workbook([['company','email'],['Acme','a@example.test'],['Beta','b@example.test']])
        bid=self.service.upload(self.p,'two.xlsx',self.preview)['batch_id']
        self.service.handle(self.p,dict(action='generate',batch_id=bid,item_ids=[1,2]))
        execute=self.pilot.execute_reviewed_action
        calls=[]
        def fail_first(p,address,action,guard):
            calls.append(action['payload']['to'])
            if len(calls)==1:return dict(state='failed')
            return execute(p,address,action,guard)
        self.pilot.execute_reviewed_action=fail_first
        result=self.service.handle(self.p,dict(action='review',batch_id=bid,items=[dict(id=i,version=1) for i in (1,2)]))
        self.service.confirm(self.p,result['confirmation_token'])
        self.assertEqual(calls,['a@example.test','b@example.test'])
        self.assertEqual([r['state'] for r in self.store.batches[bid]['items']],['failed','draft_created'])

    def test_legacy_missing_email_row_can_generate_only_after_explicit_request(self):
        bid=self.service.upload(self.p,'sample.xlsx',self.preview)['batch_id']
        row=self.store.batches[bid]['items'][0]
        row.update(state='invalid',error='缺少邮箱，请补充。')
        row['input']['email']=''
        self.assertEqual(row['state'],'invalid')
        self.service.handle(self.p,dict(action='generate',batch_id=bid,item_ids=[1]))
        self.assertEqual(self.store.batches[bid]['items'][0]['state'],'suggested')
        self.assertEqual(self.store.batches[bid]['items'][0]['input']['email'],'')

    def test_generate_and_resume_submit_after_releasing_request_lock(self):
        bid=self.service.upload(self.p,'sample.xlsx',self.preview)['batch_id']
        held=False
        @contextmanager
        def non_reentrant_lock(*args,**kwargs):
            nonlocal held
            if held: raise RuntimeError('another database session holds this batch lock')
            held=True
            try: yield
            finally: held=False
        self.store.lock=non_reentrant_lock
        self.service.handle(self.p,dict(action='generate',batch_id=bid,item_ids=[1]))
        self.assertEqual(self.store.batches[bid]['items'][0]['state'],'suggested')
        preview=self.review(bid)
        self.service.executor=type('Queued',(),{'submit':lambda *args:None})()
        self.service.confirm(self.p,preview['confirmation_token'])
        self.service.executor=Inline()
        self.service.handle(self.p,dict(action='resume',batch_id=bid))
        self.assertEqual(len(self.box.appended),1)

    def setUp(self):
        from app.mail.batch import BatchService
        self.env=patch.dict('os.environ',{'UTIDE_MAIL_ACCOUNTS_JSON':CONFIG,'UTIDE_MAIL_PILOT_USERS':'pilot-a,pilot-b'})
        self.env.start(); self.addCleanup(self.env.stop)
        self.p=Principal('pilot-a','crm-a','A',frozenset({('crm','read_own'),('crm','write_own'),('mail:a@example.test','read_own'),('mail:a@example.test','write_own')}))
        self.store=MemoryBatches(); self.mailstore=FakeStore(); self.box=FakeMailbox()
        self.pilot=PilotService(self.mailstore,lambda uid:self.p,lambda uid:(self.box,'Drafts'),lambda uid:'Signature')
        self.ensure_calls=[]
        def ensure(p,data):
            self.ensure_calls.append(data)
            return dict(business_stage='lead_ready',target_kind='business_lead',target_id=1)
        self.binding='binding-v1'
        self.generator=lambda row:dict(subject='Samples',body='Hello',facts_version='facts-v1')
        self.service=BatchService(self.store,self.pilot,ensure,self.generator,lambda uid:self.binding,Inline(),customer_lookup=lambda p,rows:{},suspect_lookup=lambda p,rows:{})
        self.preview=workbook([['company','email'],['Acme','client@example.test']])

    def upload_generate(self):
        bid=self.service.upload(self.p,'sample.xlsx',self.preview)['batch_id']
        self.service.handle(self.p,dict(action='generate',batch_id=bid,item_ids=[1]))
        return bid

    def review(self,bid):
        return self.service.handle(self.p,dict(action='review',batch_id=bid,items=[dict(id=1,version=1)]))

    def test_upload_no_side_effects_and_repeat_file_reuses_batch(self):
        a=self.service.upload(self.p,'sample.xlsx',self.preview)
        b=self.service.upload(self.p,'sample.xlsx',self.preview)
        self.assertEqual(a['batch_id'],b['batch_id'])
        self.assertEqual(self.ensure_calls,[]); self.assertEqual(self.box.appended,[])

    def test_mailbox_only_batch_can_generate_review_and_save_without_crm(self):
        self.p=Principal('pilot-a',None,'Admin',frozenset({('mail:a@example.test','read_own'),('mail:a@example.test','write_own')}))
        self.service.customer_lookup=lambda *args:(_ for _ in ()).throw(AssertionError('CRM must not be required'))
        self.service.suspect_lookup=self.service.customer_lookup
        result=self.service.upload(self.p,'sample.xlsx',self.preview)
        self.assertNotIn('查重暂未完成',result['message'])
        bid=result['batch_id']
        self.service.handle(self.p,dict(action='generate',batch_id=bid,item_ids=[1]))
        self.assertEqual(self.ensure_calls,[])
        self.assertIsNone(self.store.batches[bid]['items'][0]['target_id'])
        reviewed=self.review(bid)
        self.service.confirm(self.p,reviewed['confirmation_token'])
        self.assertEqual(len(self.box.appended),1)

    def test_suspected_customer_does_not_trigger_confirmed_duplicate_skip(self):
        self.service.suspect_lookup=lambda p,rows:{rows[0]['row_number']:['张三']}
        result=self.service.upload(self.p,'sample.xlsx',self.preview)
        self.assertIn('名称相近',result['message'])
        self.assertNotIn('已存在',result['message'])
        self.service.handle(self.p,dict(action='generate',batch_id=result['batch_id'],item_ids=[1]))
        self.assertEqual(len(self.ensure_calls),0)
        self.assertEqual(self.store.batches[result['batch_id']]['items'][0]['state'],'suggested')

    def test_suspected_query_failure_preserves_confirmed_result_without_claiming_no_duplicates(self):
        self.service.customer_lookup=lambda p,rows:{rows[0]['row_number']:['张三']}
        def unavailable(*args): raise RuntimeError('private details')
        self.service.suspect_lookup=unavailable
        result=self.service.upload(self.p,'sample.xlsx',self.preview)
        self.assertTrue(result['crm_checked'])
        self.assertFalse(result['fuzzy_checked'])
        self.assertIn('已存在',result['message'])
        self.assertIn('核查暂未完成',result['message'])
        self.assertNotIn('private',result['message'])

    def test_upload_summary_only_lists_anomalies_and_salesperson(self):
        self.preview=workbook([[],['一、客户基础信息'],['公司名称','邮箱'],['甲公司',''],['乙公司','a@example.test'],['丙公司','A@example.test'],['正常公司','normal@example.test']])
        self.service.customer_lookup=lambda p,rows:{6:['张三']}
        result=self.service.upload(self.p,'sample.xlsx',self.preview)
        self.assertTrue(result['intake_summary'])
        for value in ['读取到4条客户记录','邮箱待补充','与乙公司邮箱重复','跟进销售为张三']: self.assertIn(value,result['message'])
        for value in ['normal@example.test','正常公司','批次','表头']: self.assertNotIn(value,result['message'])
        self.assertEqual(self.ensure_calls,[])

    def test_crm_unavailable_is_explicit_but_mailbox_drafts_remain_independent(self):
        def unavailable(*args): raise RuntimeError('private connection details')
        self.service.customer_lookup=unavailable
        result=self.service.upload(self.p,'sample.xlsx',self.preview)
        self.assertFalse(result['crm_checked'])
        self.assertIn('查重暂未完成',result['message'])
        self.assertNotIn('private',result['message'])
        self.service.handle(self.p,dict(action='generate',batch_id=result['batch_id'],item_ids=[1]))
        self.assertEqual(self.ensure_calls,[])
        self.assertEqual(self.store.batches[result['batch_id']]['items'][0]['state'],'suggested')

    def test_new_draft_generation_does_not_require_crm_lookup(self):
        bid=self.service.upload(self.p,'sample.xlsx',self.preview)['batch_id']
        self.service.customer_lookup=lambda p,rows:{rows[0]['row_number']:['张三']}
        self.service.handle(self.p,dict(action='generate',batch_id=bid,item_ids=[1]))
        self.assertEqual(self.ensure_calls,[])
        self.assertEqual(self.store.batches[bid]['items'][0]['state'],'suggested')

    def test_generate_review_confirm_and_repeat_do_not_duplicate_append(self):
        bid=self.upload_generate()
        self.assertEqual(len(self.ensure_calls),0)
        self.assertEqual(self.box.appended,[])
        preview=self.review(bid)
        for text in ('client@example.test','Samples','Hello'): self.assertIn(text,preview['message'])
        self.assertEqual(self.box.appended,[])
        result=self.service.confirm(self.p,preview['confirmation_token'])
        self.assertEqual(result['type'],'result')
        self.assertEqual(self.store.batches[bid]['items'][0]['state'],'draft_created')
        self.service.confirm(self.p,preview['confirmation_token'])
        self.assertEqual(len(self.box.appended),1)

    def test_edit_invalidates_confirmation_and_binding_change_rejects(self):
        bid=self.upload_generate(); preview=self.review(bid)
        self.service.handle(self.p,dict(action='edit',batch_id=bid,item_id=1,version=1,subject='Revised',body='Text'))
        self.service.confirm(self.p,preview['confirmation_token'])
        self.assertEqual(self.box.appended,[])
        preview=self.service.handle(self.p,dict(action='review',batch_id=bid,items=[dict(id=1,version=2)]))
        self.binding='changed'
        with self.assertRaises(ValueError): self.service.confirm(self.p,preview['confirmation_token'])
        self.assertEqual(self.box.appended,[])

    def test_ambiguous_append_is_never_retried(self):
        bid=self.upload_generate(); preview=self.review(bid); self.box.fail=True
        self.service.confirm(self.p,preview['confirmation_token'])
        self.assertEqual(self.store.batches[bid]['items'][0]['state'],'outcome_unknown')
        self.service.confirm(self.p,preview['confirmation_token'])
        with self.assertRaises(ValueError): self.review(bid)
        self.assertEqual(len(self.box.appended),1)

    def test_cross_actor_and_mixed_action_fields_rejected(self):
        bid=self.upload_generate()
        other=Principal('pilot-b','crm-b','B',frozenset({('crm','read_own'),('mail:b@example.test','read_own')}))
        with self.assertRaises(HTTPException): self.service.handle(other,dict(action='status',batch_id=bid))
        with self.assertRaises(ValueError): self.service.handle(self.p,dict(action='status',batch_id=bid,body='injected'))

    def test_historical_crm_linked_rows_still_validate_their_target(self):
        bid=self.service.upload(self.p,'sample.xlsx',self.preview)['batch_id']
        self.store.batches[bid]['items'][0]['target_id']=1
        self.mailstore.target['blocked']=True
        self.service.handle(self.p,dict(action='generate',batch_id=bid,item_ids=[1]))
        self.assertEqual(self.store.batches[bid]['items'][0]['state'],'failed')
        self.assertEqual(self.box.appended,[])

    def test_recheck_binding_after_connect_before_append(self):
        bid=self.upload_generate(); preview=self.review(bid)
        def connect(uid):
            self.binding='changed-during-connect'
            return self.box,'Drafts'
        self.pilot.connector=connect
        self.service.confirm(self.p,preview['confirmation_token'])
        self.assertEqual(self.box.appended,[])

    def test_expired_review_rejected_before_claim(self):
        bid=self.upload_generate(); preview=self.review(bid)
        self.store.batches[bid]['expires_at']=datetime.now(timezone.utc)-timedelta(seconds=1)
        with self.assertRaises(ValueError): self.service.confirm(self.p,preview['confirmation_token'])
        self.assertEqual(self.box.appended,[])

    def test_model_error_is_persistent_and_can_be_retried(self):
        self.service.generator=lambda row:(_ for _ in ()).throw(RuntimeError('synthetic secret'))
        bid=self.upload_generate()
        self.assertEqual(self.store.batches[bid]['items'][0]['state'],'failed')
        self.assertNotIn('secret',self.store.batches[bid]['items'][0]['error'])
        self.service.generator=self.generator
        self.service.handle(self.p,dict(action='generate',batch_id=bid,item_ids=[1]))
        self.assertEqual(self.store.batches[bid]['items'][0]['state'],'suggested')

    def test_interrupted_claimed_action_resolves_unknown_without_append(self):
        bid=self.upload_generate(); preview=self.review(bid)
        self.service.executor=type('Queued',(),{'submit':lambda *args:None})()
        self.service.confirm(self.p,preview['confirmation_token'])
        b=self.store.batches[bid]; snap=b['snapshot'][0]
        action=self.pilot.prepare_action(self.p,'a@example.test',snap['payload'])
        action.pop('_confirmation_token'); action['state']='creating'
        action['payload']=snap['payload']
        self.mailstore.actions[action['token_hash']]=action
        b['items'][0].update(action_id=action['id'],state='saving')
        self.service.executor=Inline()
        self.service.handle(self.p,dict(action='resume',batch_id=bid))
        self.assertEqual(b['items'][0]['state'],'outcome_unknown')
        self.assertEqual(self.box.appended,[])

    def test_edit_after_pre_append_failure_executes_new_content(self):
        bid=self.upload_generate(); preview=self.review(bid)
        self.pilot.connector=lambda uid:(_ for _ in ()).throw(RuntimeError('offline'))
        self.service.confirm(self.p,preview['confirmation_token'])
        self.assertEqual(self.store.batches[bid]['items'][0]['state'],'failed')
        self.service.handle(self.p,dict(action='edit',batch_id=bid,item_id=1,version=1,subject='New subject',body='New content'))
        self.pilot.connector=lambda uid:(self.box,'Drafts')
        preview=self.service.handle(self.p,dict(action='review',batch_id=bid,items=[dict(id=1,version=2)]))
        self.service.confirm(self.p,preview['confirmation_token'])
        self.assertEqual(len(self.box.appended),1)
        self.assertIn(b'New content',self.box.appended[0])

    def test_partial_batch_success_and_different_contacts(self):
        self.preview=workbook([['company','email'],['Acme','client@example.test'],['Acme','second@example.test']])
        self.mailstore.target['addresses'].append('second@example.test')
        bid=self.service.upload(self.p,'sample.xlsx',self.preview)['batch_id']
        self.service.handle(self.p,dict(action='generate',batch_id=bid,item_ids=[1,2]))
        preview=self.service.handle(self.p,dict(action='review',batch_id=bid,items=[dict(id=1,version=1),dict(id=2,version=1)]))
        self.service.confirm(self.p,preview['confirmation_token'])
        self.assertEqual(len(self.box.appended),2)

    def test_status_previews_all_fields_and_paginates(self):
        bid=self.upload_generate()
        status=self.service.handle(self.p,dict(action='status',batch_id=bid,limit=1))
        self.assertEqual(status['items'][0]['input']['email'],'client@example.test')
        self.assertIn('Hello',status['message'])

    def test_crash_after_proposal_before_link_recovers_own_action(self):
        bid=self.upload_generate(); preview=self.review(bid)
        original=self.store.set_item
        crashed=False
        def crash(actor,address,bid,iid,**values):
            nonlocal crashed
            if values.get('action_id') and not crashed:
                crashed=True
                raise SystemExit('simulated worker death')
            return original(actor,address,bid,iid,**values)
        self.store.set_item=crash
        with self.assertRaises(SystemExit): self.service.confirm(self.p,preview['confirmation_token'])
        self.assertEqual(self.box.appended,[])
        self.service.handle(self.p,dict(action='resume',batch_id=bid))
        self.assertEqual(len(self.box.appended),1)
        self.assertEqual(self.store.batches[bid]['items'][0]['state'],'draft_created')

    def test_oversized_review_requires_smaller_group_instead_of_truncation(self):
        bid=self.upload_generate()
        self.service.handle(self.p,dict(action='edit',batch_id=bid,item_id=1,version=1,subject='Long',body='文'*10000))
        result=self.service.handle(self.p,dict(action='review',batch_id=bid,items=[dict(id=1,version=2)]))
        self.assertEqual(result['type'],'error')
        self.assertNotIn('confirmation_token',result)
