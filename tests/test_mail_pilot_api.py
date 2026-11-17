"""Exercise the signed-identity API boundary with synthetic principals and no I/O."""
import unittest
import hashlib
import hmac
import json
import os
import time
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from app import api
from app.access_control import Principal


class MailPilotApiTests(unittest.TestCase):
    def test_admin_mode_never_issues_setup_page_or_reminds_user_to_open_it(self):
        with patch.dict(os.environ,{'UTIDE_MAIL_SETUP_MODE':'admin'}), patch.object(api.mail_setup,'issue') as issue:
            for message in ['配置我的邮箱','设置我的邮件签名','邮箱授权码']:
                result=self.client.post('/api/agent/chat',json={'message':message}).json()
                self.assertIn('管理员',result['message'])
                self.assertNotIn('https://',result['message'])
                self.assertNotIn('请私聊发送',result['message'])
            issue.assert_not_called()

    def setUp(self):
        self.p = Principal('pilot-a', 'crm-a', 'A', frozenset())
        def authenticate(request):
            # The real middleware records the verified transport actor here.
            request.state.audit_actor = 'pilot-a'
            return self.p
        self.auth = patch('app.api.acl.authenticate', side_effect=authenticate)
        self.audit = patch('app.api.acl.audit')
        self.business_audit = patch.object(api.local_agent.repository, 'audit')
        self.pilot = patch('app.mail.pilot.PilotService')
        for context in (self.auth, self.audit, self.business_audit, self.pilot):
            context.start()
            self.addCleanup(context.stop)
        # Retrieve the patched constructor without constructing a real store.
        from app.mail.pilot import PilotService
        self.service = PilotService.return_value
        self.service.handle.return_value = {'type':'result', 'message':'synthetic result'}
        self.service.confirm.return_value = {'type':'result', 'state':'draft_created'}
        self.client = TestClient(api.app)

    def test_structured_request_uses_transport_principal(self):
        response = self.client.post('/api/agent/chat', json={'mail_action':{'action':'read','message_id':10}})
        self.assertEqual(response.status_code, 200)
        self.service.handle.assert_called_once_with(self.p, {'action':'read','message_id':10})

    def test_live_draft_read_keeps_the_verified_grant_and_remains_a_read(self):
        with patch('app.mail.auto_save.verify_save_grant',return_value={'intent':'save','session':'s','jti':'turn','actor':'pilot-a'}):
            response=self.client.post('/api/agent/chat',json={'mail_action':{'action':'draft_read','edit_id':'draft'}})
        self.assertEqual(response.status_code,200)
        self.service.handle.assert_called_once_with(self.p,{'action':'draft_read','edit_id':'draft'},
            grant={'intent':'save','session':'s','jti':'turn','actor':'pilot-a','transport_actor':'pilot-a'})
        self.service.save_reviewed.assert_not_called()

    def test_identity_claim_is_rejected_before_mail_service(self):
        response = self.client.post('/api/agent/chat', json={'mail_action':{'action':'read','actor':'pilot-b'}})
        self.assertEqual(response.status_code, 403)
        self.service.handle.assert_not_called()

    def test_confirmation_cannot_include_revised_body_or_text(self):
        for extra in ({'message':'Use a different subject'}, {'mail_action':{'action':'draft','body':'Changed'}}):
            with self.subTest(extra=extra):
                response = self.client.post('/api/agent/chat', json={'confirmation_token':'mp.synthetic', **extra})
                self.assertEqual(response.json()['type'], 'error')
        self.service.confirm.assert_not_called()

    def test_structured_action_cannot_silently_ignore_conversation_text(self):
        response = self.client.post('/api/agent/chat', json={'message':'Change recipient first',
                                                           'mail_action':{'action':'draft','body':'Old proposal'}})
        self.assertEqual(response.json()['type'], 'error')
        self.service.handle.assert_not_called()

    def test_confirmation_uses_transport_principal(self):
        response = self.client.post('/api/agent/chat', json={'confirmation_token':'mp.synthetic'})
        self.assertEqual(response.json()['state'], 'draft_created')
        self.service.confirm.assert_called_once_with(self.p, 'mp.synthetic', identity_verified=True)

    def test_binding_command_points_to_admin_terminal_binding_and_issues_no_web_link(self):
        # Web binding is retired: binding happens in the admin terminal with the app password only.
        with patch.object(api.mail_setup, 'issue') as issue:
            response = self.client.post('/api/agent/chat', json={'message':'配置我的邮箱'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['type'], 'result')
        self.assertIn('管理员在服务器终端绑定', response.json()['message'])
        self.assertIn('不管理签名', response.json()['message'])
        issue.assert_not_called()
        self.service.handle.assert_not_called()

    def test_binding_status_reports_saved_state_without_claiming_live_check(self):
        with patch.object(api.mail_setup, 'authorized'), patch.object(api.mail_setup, 'saved_account', return_value=None):
            response = self.client.post('/api/agent/chat', json={'message':'查看我的邮箱连接状态'})
        self.assertEqual(response.json(), {'type':'result','message':'尚未绑定本人邮箱，请联系管理员。'})
        with patch.object(api.mail_setup, 'authorized'), patch.object(api.mail_setup, 'saved_account', return_value={'username':'a@example.test'}):
            response = self.client.post('/api/agent/chat', json={'message':'查看我的邮箱连接状态'})
        self.assertIn('非实时连接检测', response.json()['message'])

    def test_signature_request_does_not_reopen_web_binding(self):
        with patch.object(api.mail_setup, 'issue') as issue:
            response = self.client.post('/api/agent/chat', json={'message':'设置我的邮件签名'})
        self.assertEqual(response.json()['type'], 'result')
        issue.assert_not_called()

    def test_binding_rejects_identity_claim_instead_of_issuing_other_users_link(self):
        with patch.object(api.mail_setup, 'issue') as issue:
            response = self.client.post('/api/agent/chat', json={'message':'配置我的邮箱', 'actor_userid':'pilot-b'})
        self.assertEqual(response.status_code, 403)
        issue.assert_not_called()


class SignedMailboxBindingTests(unittest.TestCase):
    def test_signed_channel_alias_reaches_own_binding_status_without_web_invitation(self):
        principal = Principal('pilot-a', 'crm-a', 'A', frozenset({('mail:a@example.test','write_own')}))
        body = json.dumps({'message':'查看我的邮箱连接状态'}).encode()
        timestamp, nonce, actor = str(int(time.time())), 'b' * 32, 'synthetic-channel-id'
        canonical = '\n'.join([timestamp, nonce, 'POST', '/api/agent/chat', actor,
                               'single', hashlib.sha256(body).hexdigest()])
        headers = {'content-type':'application/json', 'x-utide-actor':actor, 'x-utide-chat':'single',
                   'x-utide-timestamp':timestamp, 'x-utide-nonce':nonce,
                   'x-utide-signature':hmac.new(b'test-key',canonical.encode(),hashlib.sha256).hexdigest()}
        with patch.dict(os.environ, {
            'UTIDE_TRUSTED_BRIDGE_NETWORKS':'127.0.0.1/32',
            'UTIDE_BRIDGE_ACTOR_MAP_JSON':'{"synthetic-channel-id":"pilot-a"}',
            'UTIDE_MAIL_ACCOUNTS_JSON':'{"pilot-a":{"address":"a@example.test","password_env":"PILOT_A_PASSWORD"}}',
            'UTIDE_MAIL_PILOT_USERS':'pilot-a',
        }), patch.object(api.acl, 'bridge_key', return_value=b'test-key'), \
             patch.object(api.acl, 'get_connection', return_value=MagicMock()), \
             patch.object(api.acl, 'load_principal', return_value=principal) as load, \
             patch.object(api.acl, 'audit'), \
             patch.object(api.mail_setup, 'authorized'), \
             patch.object(api.mail_setup, 'saved_account', return_value={'username':'a@example.test'}) as saved, \
             patch.object(api.mail_setup, 'issue') as issue:
            with TestClient(api.app, client=('127.0.0.1',1234)) as client:
                response = client.post('/api/agent/chat',content=body,headers=headers)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['type'],'result')
        # Web binding stays retired even for a signed channel alias.
        issue.assert_not_called()
        saved.assert_called_once_with('pilot-a')
        self.assertTrue(load.call_args_list)
        self.assertTrue(all(call.args == ('pilot-a',) for call in load.call_args_list))


if __name__ == '__main__':
    unittest.main()
