import unittest
from app.mail.sending_batch import quality_issues

class QualityTests(unittest.TestCase):
    def test_invalid_recipient_and_placeholders_stop(self):
        self.assertIn('recipient_invalid',quality_issues({'to':'','subject':'Hello','body':'Hello'}))
        self.assertIn('placeholder',quality_issues({'to':'a@example.test','subject':'Hi {{company}}','body':'Hello'}))
        self.assertIn('recipient_changed',quality_issues({'to':'a@example.test','subject':'Hi','body':'Hello'},'b@example.test'))
    def test_valid_content_has_no_issues(self):
        self.assertEqual(quality_issues({'to':'a@example.test','subject':'Hello','body':'Dear team, product information attached below.'}),[])

from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
from unittest.mock import patch
import uuid
from fastapi import HTTPException
from app.mail.sending import SendingService
from app.mail.sending_batch import BatchSendingService,POLICY,fingerprint

class Receipts:
    def __init__(self,rows):self.rows={};self.drafts=rows;self.grants=set();self.submitted=set()
    def create(self,actor,address,draft_id,snapshot,expires_at=None):
        key=str(uuid.uuid4());self.rows[key]=dict(id=key,actor_userid=actor,mailbox=address,draft_id=draft_id,snapshot=deepcopy(snapshot),state='preview',expires_at=expires_at or datetime.now(timezone.utc)+timedelta(minutes=10));return key
    def get(self,actor,address,key):
        row=self.rows[str(key)]
        if row['actor_userid']!=actor or row['mailbox']!=address:raise HTTPException(404,'not own')
        return deepcopy(row)
    def submission_states(self,actor,address,ids):return {row['draft_id']:row['state'] for row in self.rows.values() if row['draft_id'] in ids and row['state']!='preview'}
    def summaries(self,actor,address,ids):return [self.get(actor,address,key) for key in ids]
    def claim(self,actor,address,key,grant,batch_scope=None):
        row=self.rows[str(key)]
        if batch_scope:
            job=self.jobs.rows[batch_scope['id']]
            if job['state']!='running' or job['approval_hash']!=batch_scope['approval_hash']:return False
        if row['draft_id'] in self.submitted or grant in self.grants or row['state']!='preview':return False
        self.grants.add(grant);self.submitted.add(row['draft_id']);row['state']='sending';return True
    def finish(self,actor,address,key,result):self.rows[str(key)].update(state=result['state'],result=result)

class Jobs:
    def __init__(self,receipts):self.rows={};self.receipts=receipts;self.busy=False;self.grants=set()
    def drafts(self,actor,address,ids):return {key:deepcopy(value) for key,value in self.receipts.drafts.items() if key in ids and value['actor_userid']==actor and value['mailbox']==address}
    def find(self,actor,address,key):return next((deepcopy(row) for row in self.rows.values() if row['request_hash']==key and row['actor_userid']==actor and row['mailbox']==address),None)
    def create(self,actor,address,key,digest,policy,source,items,state):
        identifier=str(uuid.uuid4());self.rows[identifier]=dict(id=identifier,actor_userid=actor,mailbox=address,request_hash=key,approval_hash=digest,policy_version=policy,source_batch_id=source,items=deepcopy(items),state=state,expires_at=datetime.now(timezone.utc)+timedelta(minutes=30));return deepcopy(self.rows[identifier])
    def get(self,actor,address,key):
        row=self.rows[str(key)]
        if row['actor_userid']!=actor or row['mailbox']!=address:raise HTTPException(404,'not own')
        return deepcopy(row)
    def approve(self,actor,address,key,digest,grant):
        row=self.rows[str(key)]
        if row['state']!='review':return deepcopy(row)
        if grant in self.grants:raise ValueError('grant used')
        self.grants.add(grant);row.update(state='queued',grant_key=grant,deadline=datetime.now(timezone.utc)+timedelta(hours=4))
        for item in row['items']:self.receipts.rows[item['send_id']]['expires_at']=row['deadline']
        return deepcopy(row)
    @contextmanager
    def lock(self,*args):
        if self.busy:raise ValueError('busy')
        self.busy=True
        try:yield
        finally:self.busy=False
    def state(self,actor,address,key,state,reason=''):
        if self.rows[str(key)]['state']!='cancelled':self.rows[str(key)].update(state=state,reason=reason)
    def cancel(self,actor,address,key):self.rows[str(key)]['state']='cancelled'
    def pending_approved(self,policy):return [deepcopy(row) for row in self.rows.values() if row['state']=='queued' and row.get('grant_key') and row['policy_version']==policy]
    def recover_status(self,actor,address,key):
        if not self.busy and self.rows[str(key)]['state']=='running':self.state(actor,address,key,'paused','worker_interrupted')

class Held:
    def __init__(self):self.tasks=[]
    def submit(self,*args):self.tasks.append(args)
    def run(self):
        task=self.tasks.pop(0);task[0](*task[1:])

class BatchSendingTests(unittest.TestCase):
    def setUp(self):
        self.actor=SimpleNamespace(userid='actor');self.address='own@example.test';self.calls=[]
        self.drafts={};self.live={}
        for index in range(4):
            key=str(uuid.uuid4());payload={'to':f'client{index}@example.test','subject':f'Subject {index}','body':'Dear team, we can provide product details.'}
            self.drafts[key]=dict(id=key,state='draft_created',actor_userid='actor',mailbox=self.address,payload=payload)
            self.live[key]=dict(payload=deepcopy(payload),raw_hash='raw-'+key)
        self.receipts=Receipts(self.drafts);self.jobs=Jobs(self.receipts);self.receipts.jobs=self.jobs;self.executor=Held()
        pilot=SimpleNamespace(authorize=lambda *a:self.address,connector=lambda *a:(SimpleNamespace(logout=lambda:None),'Drafts'),
            store=SimpleNamespace(draft=lambda p,address,key:self.drafts[str(key)]),live_snapshot=lambda p,address,row:deepcopy(self.live[str(row['id'])]))
        self.single=SendingService(self.receipts,pilot,lambda *a:self.actor,lambda *a:self.calls.append(a) or {'state':'accepted'})
        self.service=BatchSendingService(self.jobs,self.single,source=SimpleNamespace(),executor=self.executor,sleeper=lambda *a:None)
        for context in (patch.dict('os.environ',{'UTIDE_MAIL_SEND_ENABLED':'1'}),patch('app.mail.sending_batch.read_draft_snapshot',side_effect=lambda box,folder,old:deepcopy(self.live[str(old['id'])])),patch('app.mail.auto_save.bridge_key',return_value=b'synthetic-key')):
            context.start();self.addCleanup(context.stop)
        self.context=dict(actor='actor',session='s',task='s#1')
    def preview(self):return self.service.handle(self.actor,{'action':'batch_preview','draft_ids':list(self.drafts)},context=self.context)
    def grant(self,job):return dict(actor='actor',intent='batch_send',session='s',jti='approval',scope={'send_batch_id':job,'approval_hash':self.jobs.rows[job]['approval_hash']})
    def approve(self,job,grant=None):return self.service.handle(self.actor,{'action':'batch_approve','send_batch_id':job},grant or self.grant(job))
    def test_preview_freezes_all_but_returns_only_three_samples_and_never_sends(self):
        result=self.preview();self.assertEqual(len(result['samples']),3);self.assertEqual(result['total'],4);self.assertEqual(self.calls,[]);self.assertIn('review_token',result)
        self.assertEqual(self.preview()['send_batch_id'],result['send_batch_id']);self.assertEqual(len(self.jobs.rows),1);self.assertEqual(len(self.receipts.rows),4)
    def test_approve_queues_and_worker_reuses_single_submission_ledger(self):
        job=self.preview()['send_batch_id'];self.approve(job);self.assertEqual(self.calls,[]);self.executor.run()
        self.assertEqual(self.jobs.rows[job]['state'],'completed');self.assertEqual(len(self.calls),4)
        self.approve(job);self.assertEqual(self.executor.tasks,[]);self.assertEqual(len(self.calls),4)
    def test_single_wrong_job_and_wrong_hash_grants_cannot_approve_batch(self):
        job=self.preview()['send_batch_id']
        for grant in [dict(self.grant(job),intent='send'),dict(self.grant(job),actor='other'),dict(self.grant(job),scope={'send_batch_id':str(uuid.uuid4()),'approval_hash':'a'*64})]:
            with self.assertRaises(HTTPException):self.approve(job,grant)
        self.assertEqual(self.executor.tasks,[])
    def test_edit_after_preview_blocks_approval(self):
        job=self.preview()['send_batch_id'];key=list(self.live)[-1];self.live[key]['payload']['body']='Edited'
        with self.assertRaises(ValueError):self.approve(job)
        self.assertEqual(self.executor.tasks,[]);self.assertEqual(self.calls,[])
    def test_duplicate_recipient_or_placeholder_blocks_whole_batch(self):
        keys=list(self.live);self.live[keys[1]]['payload']['to']=self.live[keys[0]]['payload']['to'];self.live[keys[2]]['payload']['body']='Dear [Name]'
        result=self.preview();self.assertEqual(result['state'],'blocked')
        with self.assertRaises(ValueError):self.approve(result['send_batch_id'])
        self.assertEqual(self.calls,[])
    def test_distinct_messages_to_same_recipient_require_review_but_are_not_blocked(self):
        keys=list(self.live)
        self.live[keys[1]]['payload']['to']=self.live[keys[0]]['payload']['to']
        result=self.preview()
        self.assertEqual(result['state'],'review')
        self.assertTrue(result['recipient_warnings'])
        self.assertEqual(self.calls,[])
        self.approve(result['send_batch_id']);self.executor.run()
        self.assertEqual(len(self.calls),4)

    def test_same_recipient_and_same_message_content_remain_blocked(self):
        keys=list(self.live)
        self.live[keys[1]]['payload']=deepcopy(self.live[keys[0]]['payload'])
        result=self.preview()
        self.assertEqual(result['state'],'blocked')
        self.assertIn('duplicate_message',result['quality_issues'][0]['issues'])
        self.assertEqual(self.calls,[])

    def test_cancel_stops_remaining_after_current_submission(self):
        job=self.preview()['send_batch_id'];self.approve(job)
        def submit(*args):self.calls.append(args);self.jobs.cancel('actor',self.address,job);return {'state':'accepted'}
        self.single.sender=submit;self.executor.run();self.assertEqual(len(self.calls),1);self.assertEqual(self.jobs.rows[job]['state'],'cancelled')
    def test_uncertain_submission_pauses_and_repeated_approval_never_retries(self):
        job=self.preview()['send_batch_id'];self.approve(job);self.single.sender=lambda *a:self.calls.append(a) or {'state':'outcome_unknown'}
        self.executor.run();self.assertEqual(len(self.calls),1);self.assertEqual(self.jobs.rows[job]['state'],'paused')
        self.approve(job);self.assertEqual(self.executor.tasks,[])
    def test_worker_checks_edits_and_approval_fingerprint_again(self):
        job=self.preview()['send_batch_id'];self.approve(job);self.jobs.rows[job]['items'][0]['draft_id']=str(uuid.uuid4())
        self.executor.run();self.assertEqual(self.calls,[]);self.assertEqual(self.jobs.rows[job]['state'],'paused')
    def test_cross_owner_and_interrupted_status_do_not_send(self):
        job=self.preview()['send_batch_id'];self.jobs.rows[job]['actor_userid']='other'
        with self.assertRaises(HTTPException):self.service.handle(self.actor,{'action':'batch_status','send_batch_id':job})
        self.jobs.rows[job]['actor_userid']='actor';self.jobs.rows[job]['state']='running'
        result=self.service.handle(self.actor,{'action':'batch_status','send_batch_id':job});self.assertEqual(result['state'],'paused');self.assertEqual(self.calls,[])

    def test_cancel_during_imap_recheck_stops_before_atomic_claim(self):
        job=self.preview()['send_batch_id'];self.approve(job)
        original=self.single.pilot.live_snapshot
        def cancel_before_claim(*args):self.jobs.cancel('actor',self.address,job);return original(*args)
        self.single.pilot.live_snapshot=cancel_before_claim
        self.executor.run();self.assertEqual(self.calls,[]);self.assertEqual(self.jobs.rows[job]['state'],'cancelled')
    def test_restart_recovers_only_approved_never_started_queue(self):
        job=self.preview()['send_batch_id'];self.approve(job);self.executor.tasks=[]
        self.service.recover_queued();self.assertEqual(len(self.executor.tasks),1)
        self.executor.run();self.assertEqual(len(self.calls),4)
        self.service.recover_queued();self.assertEqual(self.executor.tasks,[])

class BatchGrantTests(unittest.TestCase):
    def test_review_proof_is_not_execution_authority(self):
        from app.mail.auto_save import issue_batch_review,verify_batch_send_grant,verify_send_grant
        with patch('app.mail.auto_save.bridge_key',return_value=b'synthetic-key'):
            proof=issue_batch_review({'actor':'a','session':'s','task':'t'},str(uuid.uuid4()),'a'*64)
            self.assertIsNone(verify_batch_send_grant({'x-utide-batch-send-grant':proof},'a'))
            self.assertIsNone(verify_send_grant({'x-utide-send-grant':proof},'a'))
