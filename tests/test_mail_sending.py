import unittest
from unittest.mock import patch
from app.mail.sending import submit_smtp

class SMTP:
    def __init__(self,stage=None):self.stage=stage;self.calls=[]
    def login(self,*args):self.calls.append('login')
    def mail(self,*args):self.calls.append('mail');return 250,b'ok'
    def rcpt(self,*args):self.calls.append('rcpt');return 250,b'ok'
    def data(self,*args):
        self.calls.append('data')
        if self.stage=='data':raise TimeoutError('private secret must not escape')
        return 250,b'queued'
    def quit(self):
        if self.stage=='quit':raise OSError('quit failed')
    def close(self):pass

class SendingTests(unittest.TestCase):
    def test_submission_receipt_is_bounded_and_redacts_credentials(self):
        box=SMTP()
        box.data=lambda *args:(250,b'queued as QUEUE-123 own@example.test secret\r\n')
        result=self.run_send(box)
        self.assertEqual(result['smtp_code'],250)
        self.assertIn('QUEUE-123',result['smtp_response'])
        self.assertNotIn('secret',result['smtp_response'])
        self.assertNotIn('own@example.test',result['smtp_response'])
        self.assertNotIn('\r',result['smtp_response'])
    def run_send(self,box):
        with patch('app.mail.sending.mail_environment',return_value={'WECOM_MAIL_USERNAME':'own@example.test','WECOM_MAIL_APP_PASSWORD':'secret'}):
            return submit_smtp('actor',b'From: own@example.test\r\nTo: recipient@example.test\r\n\r\nHi','recipient@example.test',smtp_factory=lambda *a,**kw:box)
    def test_accepted_is_not_changed_by_quit_failure(self):
        for stage in (None,'quit'):
            box=SMTP(stage);self.assertEqual(self.run_send(box)['state'],'accepted');self.assertEqual(box.calls.count('data'),1)
    def test_timeout_after_data_never_retries_or_leaks_credentials(self):
        box=SMTP('data');result=self.run_send(box)
        self.assertEqual(result['state'],'outcome_unknown');self.assertNotIn('secret',str(result));self.assertEqual(box.calls.count('data'),1)
    def test_recipient_rejected_before_data(self):
        box=SMTP();box.rcpt=lambda *args:(550,b'no')
        self.assertEqual(self.run_send(box)['state'],'failed');self.assertNotIn('data',box.calls)
    def test_tls_and_fixed_host(self):
        box=SMTP()
        with patch('app.mail.sending.mail_environment',return_value={'WECOM_MAIL_USERNAME':'own@example.test','WECOM_MAIL_APP_PASSWORD':'secret'}),patch('app.mail.sending.smtplib.SMTP_SSL',return_value=box) as factory:
            submit_smtp('actor',b'From: own@example.test\r\nTo: recipient@example.test\r\n\r\nHi','recipient@example.test')
        args,kw=factory.call_args;self.assertEqual(args,('smtp.exmail.qq.com',465));self.assertTrue(kw['context'].check_hostname)

from copy import deepcopy
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
from fastapi import HTTPException
from app.mail.sending import SendingService

class Ledger:
    def __init__(self):self.rows={};self.claims=set()
    def create(self,actor,address,draft_id,snapshot):
        key='22222222-2222-4222-8222-222222222222'
        self.rows[key]=dict(id=key,actor=actor,actor_userid=actor,mailbox=address,draft_id=draft_id,snapshot=deepcopy(snapshot),state='preview',expires_at=datetime.now(timezone.utc)+timedelta(minutes=10));return key
    def get(self,actor,address,key):return deepcopy(self.rows[str(key)])
    def claim(self,actor,address,key,grant):
        if grant in self.claims or self.rows[str(key)]['state']!='preview':return False
        self.claims.add(grant);self.rows[str(key)]['state']='sending';return True
    def finish(self,actor,address,key,result):self.rows[str(key)].update(state=result['state'],result=result)

class ServiceTests(unittest.TestCase):
    def test_accepted_receipt_tracks_identity_without_claiming_delivery(self):
        key=self.preview()
        result=self.service.handle(self.actor,{'action':'send','send_id':key},self.grant)
        receipt=result['result']
        self.assertEqual(receipt['message_id'],'<utide-'+self.draft+'@example.test>')
        self.assertEqual(receipt['envelope_to'],'client@example.test')
        self.assertEqual(receipt['delivery_state'],'unconfirmed')
        self.assertIsNotNone(datetime.fromisoformat(receipt['submitted_at']).tzinfo)
        self.assertEqual(receipt['draft_cleanup'],'not_requested')
        status=self.service.handle(self.actor,{'action':'status','send_id':key})
        self.assertEqual(status['result'],receipt)
        self.assertEqual(len(self.calls),1)
    def setUp(self):
        self.actor=SimpleNamespace(userid='actor');self.ledger=Ledger();self.calls=[]
        self.snapshot={'payload':{'to':'client@example.test','subject':'Hello','body':'Test body'},'raw_hash':'hash'}
        self.pilot=SimpleNamespace(authorize=lambda *a:'own@example.test',store=SimpleNamespace(draft=lambda *a:{'id':a[-1]}),live_snapshot=lambda *a:deepcopy(self.snapshot))
        self.service=SendingService(self.ledger,self.pilot,lambda *a:self.actor,lambda *a:self.calls.append(a) or {'state':'accepted'})
        self.env=patch.dict('os.environ',{'UTIDE_MAIL_SEND_ENABLED':'1'});self.env.start();self.addCleanup(self.env.stop)
        self.grant=dict(actor='actor',intent='send',session='session',jti='trusted-turn')
        self.draft='11111111-1111-4111-8111-111111111111'
        import hashlib
        self.grant['scope']={'draft_id':self.draft,'raw_hash':'hash',
            'subject_hash':hashlib.sha256(b'Hello').hexdigest()}
    def preview(self):return self.service.handle(self.actor,{'action':'preview','draft_id':self.draft})['send_id']
    def test_preview_never_sends_and_save_grant_cannot_send(self):
        key=self.preview();self.assertEqual(self.calls,[])
        for intent in ('save','no_save'):
            with self.assertRaises(HTTPException):self.service.handle(self.actor,{'action':'send','send_id':key},dict(self.grant,intent=intent))
        self.assertEqual(self.calls,[])
    def test_explicit_send_submits_once_and_repeated_call_is_status(self):
        key=self.preview();request={'action':'send','send_id':key}
        self.assertEqual(self.service.handle(self.actor,request,self.grant)['state'],'accepted')
        self.assertEqual(self.service.handle(self.actor,request,self.grant)['state'],'accepted')
        self.assertEqual(len(self.calls),1)
    def test_changed_draft_and_wrong_actor_stop_before_smtp(self):
        key=self.preview();self.snapshot['payload']['body']='Changed'
        with self.assertRaises(ValueError):self.service.handle(self.actor,{'action':'send','send_id':key},self.grant)
        with self.assertRaises(HTTPException):self.service.handle(self.actor,{'action':'send','send_id':key},dict(self.grant,actor='other'))
        self.assertEqual(self.calls,[])
    def test_disabled_default_and_missing_recipient(self):
        with patch.dict('os.environ',{'UTIDE_MAIL_SEND_ENABLED':'0'}):
            with self.assertRaises(HTTPException):self.preview()
        self.snapshot['payload']['to']=''
        with self.assertRaises(ValueError):self.preview()
    def test_single_send_rejects_unfilled_placeholders_and_header_controls(self):
        for field,value in [('body','Dear [name], hello'),('subject','Hello\r\nBcc: other@example.test')]:
            with self.subTest(field=field):
                original=deepcopy(self.snapshot)
                self.snapshot['payload'][field]=value
                with self.assertRaises(ValueError):self.preview()
                self.snapshot=original
        self.assertEqual(self.calls,[])
    def test_html_is_preserved_for_smtp_but_not_dumped_into_model_context(self):
        self.snapshot['html_body']='<p>Test body</p><p>Signature</p>'
        preview=self.service.handle(self.actor,{'action':'preview','draft_id':self.draft})
        self.assertNotIn('_html_body',preview['data'])
        self.service.handle(self.actor,{'action':'send','send_id':preview['send_id']},self.grant)
        from email import policy
        from email.parser import BytesParser
        message=BytesParser(policy=policy.default).parsebytes(self.calls[0][1])
        self.assertIn('Signature',message.get_body(preferencelist=('html',)).get_content())

    def test_unknown_result_is_not_retried(self):
        self.service.sender=lambda *a:self.calls.append(a) or {'state':'outcome_unknown'}
        key=self.preview();request={'action':'send','send_id':key}
        for _ in range(2):self.assertEqual(self.service.handle(self.actor,request,self.grant)['state'],'outcome_unknown')
        self.assertEqual(len(self.calls),1)

    def test_accepted_but_result_write_failed_never_resubmits(self):
        key=self.preview();request={'action':'send','send_id':key}
        def fail_finish(*args):raise OSError('simulated database interruption')
        self.ledger.finish=fail_finish
        self.assertEqual(self.service.handle(self.actor,request,self.grant)['state'],'outcome_unknown')
        self.assertEqual(self.service.handle(self.actor,request,self.grant)['state'],'sending')
        self.assertEqual(len(self.calls),1)

class SendGrantTests(unittest.TestCase):
    def test_send_requires_separate_header_and_cannot_authorize_draft(self):
        from app.mail.auto_save import verify_send_grant,verify_save_grant
        from tests.test_mail_auto_save import make_grant
        key=b'test-key'
        with patch('app.mail.auto_save.bridge_key',return_value=key):
            token=make_grant(key,'actor',intent='send')
            self.assertEqual(verify_send_grant({'x-utide-send-grant':token},'actor')['intent'],'send')
            self.assertIsNone(verify_save_grant({'x-utide-grant':token},'actor'))
            self.assertIsNone(verify_send_grant({'x-utide-send-grant':token},'other'))
            old=make_grant(key,'actor',intent='save')
            self.assertIsNone(verify_send_grant({'x-utide-send-grant':old},'actor'))
