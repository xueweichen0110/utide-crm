import base64
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import api
from app.access_control import Principal


class BatchApiTests(unittest.TestCase):
    def setUp(self):
        self.p=Principal('QiGang','QiGang','Q',frozenset())
        for context in (patch('app.api.acl.authenticate',return_value=self.p),patch('app.api.acl.audit'),
                        patch.object(api.local_agent,'handle',return_value={'type':'error','message':'legacy'}),
                        patch.object(api.local_agent.repository,'audit'),
                        patch('app.mail.batch.BatchService')):
            obj=context.start(); self.addCleanup(context.stop)
            if hasattr(obj,'return_value') and context.attribute=='BatchService': self.service=obj.return_value
        self.client=TestClient(api.app)

    def test_batch_action_and_confirmation_dispatch(self):
        self.service.handle.return_value={'type':'result','message':'batch status'}
        response=self.client.post('/api/agent/chat',json={'mail_batch_action':{'action':'status','batch_id':'123'}})
        self.assertEqual(response.json()['message'],'batch status')
        self.service.handle.assert_called_once_with(self.p,{'action':'status','batch_id':'123'},grant=None)
        self.service.confirm.return_value={'type':'result','message':'batch confirmed'}
        self.assertEqual(self.client.post('/api/agent/chat',json={'confirmation_token':'mb.example'}).json()['message'],'batch confirmed')

    def test_mixed_fields_are_rejected_in_all_directions(self):
        for payload in (
            {'mail_batch_action':{'action':'status','batch_id':'123'},'mail_action':{'action':'status'}},
            {'mail_batch_action':{'action':'status','batch_id':'123'},'lead_action':{'action':'search'}},
            {'confirmation_token':'mb.example','message':'save'},
            {'confirmation_token':'mp.example','mail_batch_action':{'action':'status','batch_id':'123'}},
        ):
            response=self.client.post('/api/agent/chat',json=payload)
            self.assertIn(response.status_code,(200,400,422))
            self.assertEqual(response.json().get('type'),'error')
        self.service.handle.assert_not_called(); self.service.confirm.assert_not_called()

    def test_upload_uses_trusted_actor_and_validates_base64(self):
        self.service.upload.return_value={'type':'result','batch_id':'123','message':'preview'}
        response=self.client.post('/api/agent/mail-batches/upload',json={'filename':'a.xlsx','content':base64.b64encode(b'xlsx').decode()})
        self.assertEqual(response.status_code,200)
        self.service.upload.assert_called_once_with(self.p,'a.xlsx',b'xlsx',None)
        self.assertEqual(self.client.post('/api/agent/mail-batches/upload',json={'filename':'a.xlsx','content':'*bad'}).status_code,400)

    def test_upload_preflight_authorizes_without_reading_file(self):
        response=self.client.post('/api/agent/mail-batches/upload',json={'preflight':True})
        self.assertEqual(response.status_code,200)
        self.service.authorize.assert_called_once_with(self.p,True)
        self.service.upload.assert_not_called()
