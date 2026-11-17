import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from fastapi import HTTPException
from app import api
from app.access_control import Principal

class SendApiTests(unittest.TestCase):
    def test_transport_alias_is_verified_then_mapped_for_send(self):
        from tests.test_mail_auto_save import make_grant
        async def authenticated(request):
            request.state.audit_actor='transport-a'
            return self.p
        token=make_grant(b'test-key','transport-a',intent='send')
        with patch('app.api.acl.authenticate',side_effect=authenticated),patch('app.mail.auto_save.bridge_key',return_value=b'test-key'),patch('app.mail.sending.SendingService') as service:
            service.return_value.handle.return_value={'type':'result','state':'accepted'}
            result=self.client.post('/api/agent/chat',json={'mail_send_action':{'action':'send','send_id':'22222222-2222-4222-8222-222222222222'}},headers={'x-utide-send-grant':token})
            self.assertEqual(result.status_code,200)
            grant=service.return_value.handle.call_args.args[2]
            self.assertIsNotNone(grant)
            self.assertEqual(grant['actor'],self.p.userid)
            self.assertEqual(grant['transport_actor'],'transport-a')
    def test_draft_conflict_keeps_specific_reason_instead_of_smtp_guess(self):
        from app.mail.pilot import DraftConflict
        with patch('app.mail.sending.SendingService') as service:
            service.return_value.handle.side_effect=DraftConflict('draft_merge_unsupported','原稿格式无法安全解析；未发送。')
            result=self.client.post('/api/agent/chat',json={'mail_send_action':{'action':'preview','draft_id':'22222222-2222-4222-8222-222222222222'}}).json()
            self.assertEqual(result['error_code'],'draft_merge_unsupported')
            self.assertFalse(result['retryable'])
            self.assertFalse(result['allow_create_fallback'])
    def setUp(self):
        self.p=Principal('actor',None,'Actor',frozenset())
        for item in (patch('app.api.acl.authenticate',return_value=self.p),patch('app.api.acl.audit')):
            item.start();self.addCleanup(item.stop)
        self.client=TestClient(api.app)
    def test_api_passes_only_verified_sender_grant(self):
        with patch('app.mail.sending.SendingService') as service,patch('app.mail.auto_save.verify_send_grant',return_value=None):
            service.return_value.handle.side_effect=HTTPException(403,'缺少发送授权')
            response=self.client.post('/api/agent/chat',json={'mail_send_action':{'action':'send','send_id':'22222222-2222-4222-8222-222222222222'}})
            self.assertEqual(response.status_code,403)
            self.assertEqual(service.return_value.handle.call_args.args[0].userid,'actor')
            self.assertIsNone(service.return_value.handle.call_args.args[2])
    def test_send_cannot_mix_with_draft_or_old_confirmation(self):
        for extra in ({'mail_action':{'action':'draft'}},{'confirmation_token':'mp.not-send'}):
            with patch('app.mail.sending.SendingService') as service:
                response=self.client.post('/api/agent/chat',json={'mail_send_action':{'action':'status'},**extra})
                service.assert_not_called()
                self.assertTrue(response.status_code>=400 or response.json()['type']=='error')

    def test_batch_approval_uses_its_own_grant_and_context_headers(self):
        with patch('app.mail.sending_batch.BatchSendingService') as service,patch('app.mail.auto_save.verify_batch_send_grant',return_value=None),patch('app.mail.auto_save.verify_save_grant',return_value=None):
            service.return_value.handle.side_effect=HTTPException(403,'缺少本批授权')
            response=self.client.post('/api/agent/chat',json={'mail_send_action':{'action':'batch_approve','send_batch_id':'22222222-2222-4222-8222-222222222222'}})
            self.assertEqual(response.status_code,403)
            args=service.return_value.handle.call_args.args
            self.assertIsNone(args[2]);self.assertIsNone(args[3])
