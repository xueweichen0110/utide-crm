import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import api
from app.access_control import Principal
from tests.test_company_research import MemoryStore
from psycopg.errors import UndefinedTable

class CompanyResearchApiTests(unittest.TestCase):
    def test_missing_schema_reports_setup_error_without_browser_fallback(self):
        principal=Principal('public-user',None,'Public',frozenset())
        with patch('app.api.acl.authenticate',return_value=principal),patch('app.api.acl.audit'), \
             patch('app.company_research.handle_company_research',side_effect=UndefinedTable('missing')):
            response=TestClient(api.app).post('/api/agent/chat',json={'research_action':{'action':'company_start','companies':[{'company_name':'Example'}]}})
            self.assertEqual(response.status_code,503)
            self.assertEqual(response.json()['error_code'],'research_schema_missing')
    def test_public_research_uses_authenticated_actor_without_mailbox_or_crm(self):
        principal=Principal('public-user',None,'Public',frozenset())
        store=MemoryStore()
        with patch('app.api.acl.authenticate',return_value=principal),patch('app.api.acl.audit'), \
             patch('app.company_research.CompanyResearchStore',return_value=store),patch('app.company_research.schedule_job'), \
             patch('app.mail.pilot.PilotService') as mailbox:
            client=TestClient(api.app)
            response=client.post('/api/agent/chat',json={'research_action':{'action':'company_start','companies':[{'company_name':'Example'}]}})
            self.assertEqual(response.status_code,200);self.assertEqual(store.job['actor_userid'],'public-user')
            mailbox.assert_not_called()
            rejected=client.post('/api/agent/chat',json={'research_action':{'action':'company_start','actor':'other','companies':[{'company_name':'Example'}]}})
            self.assertEqual(rejected.status_code,403)
