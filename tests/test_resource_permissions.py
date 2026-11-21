import unittest
from unittest.mock import patch
from fastapi import HTTPException
from app.access_control import Principal, effective_grants, reject_identity_parameters
from app.agent.service import LocalAgentService
from app.mail.accounts import authorize_mail, mail_environment

def principal(uid, grants, owner=None):
    return Principal(uid,owner or uid,uid,frozenset(grants))

class Repo:
    def __init__(self): self.logs=[]
    def audit(self,*args): self.logs.append(args)
    def priority_leads(self,limit): return [{'company_name':'Pool customer'}]

class PermissionsTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict('os.environ', {
            'UTIDE_MAIL_PILOT_USERS': '',
            'UTIDE_MAIL_MAX_USERS': '2',
            'UTIDE_MAIL_ACCOUNTS_JSON':
                '{"QiGang":{"address":"qigang@utidebio.com","password_env":"TEST_MAIL_PASSWORD"}}',
        }))
        self.admin=principal('cxw',[('crm','admin'),('ai_crm','admin')])
        self.qigang=principal('QiGang',[('crm','admin'),('ai_crm','admin'),('mail:qigang@utidebio.com','read_own'),('mail:qigang@utidebio.com','write_own')])
        self.sales=principal('sales-a',[('crm','read_own'),('crm','write_own'),('ai_crm','read_all')], 'crm-a')
    def test_admins_all_crm(self):
        for p in [self.admin,self.qigang]:
            for action in ['read','write']: p.require('crm',action,'other')
    def test_sales_own(self):
        for action in ['read','write']: self.sales.require('crm',action,'crm-a')
        self.assertEqual(self.sales.scope('crm','read'),'crm-a')
    def test_sales_cross_owner_denied(self):
        for action in ['read','write']:
            for owner in ['crm-b',None,'sales-a']:
                with self.assertRaises(HTTPException): self.sales.require('crm',action,owner)
    def test_ai_independent(self):
        self.sales.require('ai_crm','read','another')
        with self.assertRaises(HTTPException): self.sales.require('ai_crm','write','another')
        with self.assertRaises(HTTPException): principal('sales-a',[('crm','read_all')]).require('ai_crm','read')
    def test_qigang_mail(self):
        for action in ['read','write']: self.assertEqual(authorize_mail('QiGang',action,self.qigang),'qigang@utidebio.com')
    def test_admin_does_not_grant_mail(self):
        with patch.dict('os.environ',{'UTIDE_MAIL_ACCOUNTS_JSON':'{"cxw":{"address":"owner@example.test","password_env":"CXW_PASSWORD"}}'}):
            with self.assertRaises(HTTPException): authorize_mail('cxw','read',self.admin)
        with self.assertRaises(ValueError): authorize_mail('QiGang','read',self.sales)
    def test_missing_mail_identity(self):
        with self.assertRaises(ValueError): mail_environment(None,{})
    def test_forged_fields(self):
        for field in ['user_id','actor','salesperson_id','salesperson_userid','outreach_owner_userid']:
            with self.assertRaises(HTTPException): reject_identity_parameters({'nested':[{field:'cxw'}]})
    def test_service_pool_and_denied_write(self):
        service=LocalAgentService(Repo())
        with patch('app.agent.service.load_principal',return_value=self.sales):
            self.assertEqual(service.handle('列出客户',actor_userid='sales-a')['type'],'leads')
            self.assertEqual(service.handle('筛选客户',actor_userid='sales-a')['type'],'forbidden')
    def test_confirmation_identity_and_revocation(self):
        calls=[]
        service=LocalAgentService(Repo(),lambda a,t: calls.append(a) or {'ok':True,'output':''})
        with patch('app.agent.service.load_principal',return_value=self.qigang):
            result=service.handle('为 LS-000001 创建草稿',actor_userid='QiGang')
            self.assertEqual(result['type'],'confirmation',result.get('message'))
            token=result['confirmation_token']
        with patch('app.agent.service.load_principal',return_value=self.admin):
            self.assertEqual(service.handle('',token,'cxw')['type'],'forbidden')
        revoked=principal('QiGang',[('crm','admin')])
        with patch('app.agent.service.load_principal',return_value=revoked):
            self.assertEqual(service.handle('',token,'QiGang')['type'],'forbidden')
        self.assertEqual(calls,[])
        with patch('app.agent.service.load_principal',return_value=self.qigang):
            self.assertEqual(service.handle('',token,'QiGang')['type'],'result')
            self.assertEqual(service.handle('',token,'QiGang')['type'],'error')
        self.assertIn('QiGang',calls[0]); self.assertEqual(len(calls),1)
    def test_help_keyword_cannot_bypass_authorization(self):
        service=LocalAgentService(Repo())
        no_grants=principal('sales-a',[])
        with patch('app.agent.service.load_principal',return_value=no_grants):
            for message in ['帮助 今日待跟进','帮助 外联概览','帮助 确认退信 LS-000001']:
                # A help message may be allowed only if no protected operation occurs.
                result=service.handle(message,actor_userid='sales-a')
                self.assertIn(result['type'],['help','forbidden'])

    def test_missing_identity_denied(self):
        service=LocalAgentService(Repo())
        self.assertEqual(service.handle('列出客户')['type'],'forbidden')

if __name__=='__main__': unittest.main()


class SharedPoolTests(unittest.TestCase):
    def test_active_account_gets_pool_read_only(self):
        grants = effective_grants([('crm','read_own')])
        self.assertIn(('ai_crm','read_all'), grants)
        self.assertNotIn(('ai_crm','write_all'), grants)

    def test_customer_and_mail_are_not_inferred(self):
        grants = effective_grants([('crm','read_own'),('crm','write_own')])
        self.assertNotIn(('crm','read_all'), grants)
        self.assertNotIn(('crm','write_all'), grants)
        self.assertFalse(any(resource == 'mail' for resource, _ in grants))

    def test_shared_pool_write_needs_explicit_grant(self):
        read_only = Principal('sales-b','crm-b','sales-b',
                              effective_grants([('crm','read_own')]))
        read_only.require('ai_crm','read','someone-else')
        with self.assertRaises(HTTPException):
            read_only.require('ai_crm','write','someone-else')
        writer = Principal('sales-b','crm-b','sales-b',
                           effective_grants([('ai_crm','write_all')]))
        writer.require('ai_crm','write','someone-else')
