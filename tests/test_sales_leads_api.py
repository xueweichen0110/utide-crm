import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import api
from app.access_control import Principal


class LeadApiTests(unittest.TestCase):
    def setUp(self):
        self.p=Principal('actor-a','crm-a','A',frozenset())
        for context in (patch.object(api.local_agent,'handle',return_value={'type':'error','message':'legacy route'}),
                        patch.object(api.local_agent.repository,'audit'),
                        patch('app.api.acl.authenticate',return_value=self.p),patch('app.api.acl.audit'),
                        patch('app.leads.service.LeadService')):
            mock=context.start()
            self.addCleanup(context.stop)
            self.last=mock
        self.service=self.last.return_value
        self.service.handle.return_value={'type':'result','business_stage':'lead_ready'}
        self.service.confirm.return_value={'type':'result','business_stage':'converted'}
        self.client=TestClient(api.app)

    def test_structured_lead_request_passes_trusted_principal(self):
        data={'action':'search','q':'Alpha'}
        response=self.client.post('/api/agent/chat',json={'lead_action':data})
        self.assertEqual(response.status_code,200)
        self.service.handle.assert_called_once_with(self.p,data)

    def test_conversion_confirmation_has_separate_routing(self):
        response=self.client.post('/api/agent/chat',json={'confirmation_token':'lc.synthetic'})
        self.assertEqual(response.json()['business_stage'],'converted')
        self.service.confirm.assert_called_once_with(self.p,'lc.synthetic')

    def test_mixed_actions_and_identity_injection_do_not_execute(self):
        for data in ({'lead_action':{'action':'search'},'mail_action':{'action':'status'}},
                     {'lead_action':{'action':'search'},'message':'also write'},
                     {'lead_action':{'action':'search'},'confirmation_token':'lc.x'},
                     {'lead_action':{'action':'search'},'confirmation_token':'mp.x'},
                     {'confirmation_token':'lc.x','mail_action':{'action':'status'}},
                     {'lead_action':{'action':'ensure','owner':'crm-b'}}):
            with self.subTest(data=data):
                response=self.client.post('/api/agent/chat',json=data)
                self.assertTrue(response.status_code>=400 or response.json().get('type')=='error')
        self.service.handle.assert_not_called()
        self.service.confirm.assert_not_called()


if __name__=='__main__':unittest.main()
