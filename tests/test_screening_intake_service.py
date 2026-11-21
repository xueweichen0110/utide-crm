import unittest
from unittest.mock import MagicMock, patch
from datetime import datetime,timedelta,timezone
from fastapi import HTTPException
from app.screening.intake_service import ScreeningIntakeService
from app.access_control import Principal


class Cursor:
    def __init__(self,user,grants):self.user,self.grants,self.calls=user,grants,[]
    def execute(self,statement,params=()):self.calls.append((statement,params))
    def fetchone(self):return self.user
    def fetchall(self):return self.grants


class TransactionPermissionTests(unittest.TestCase):
    def test_auto_intake_company_public_email_keeps_name_empty(self):
        email = 'sales@acme.test'
        mailbox = 'sales@example.test'
        mail = {'actor_userid':'nep', 'mailbox':mailbox, 'direction':'outbound',
                'event_kind':'sent', 'sent_at':datetime.now(timezone.utc),
                'lead_id':None, 'customer_id':None, 'business_lead_id':None,
                'message_id':'id', 'body_text':'Dear Acme Team,', 'subject':'Acme',
                'sender_email':mailbox, 'recipient_emails':[email]}
        service, principal, cursor = self.service(
            [{'is_active':True}, mail, None, None, {'id':9}], [[{'scope':'write_own'}], []])
        cursor.rowcount = 1
        with patch('app.screening.intake_service.authorize_mail', return_value=mailbox):
            result = service.auto_create_from_mail(
                principal, 897, company_name='Acme', company_quote='Dear Acme Team,',
                contact_name='', contact_email=email, contact_kind='company_public')
        self.assertEqual(result['state'], 'created')
        detail = next(call.args[1][2].obj for call in cursor.execute.call_args_list
                      if 'INSERT INTO mail_import_rows' in call.args[0])
        self.assertEqual(detail['contacts'][0]['kind'], 'company_public')
        self.assertEqual(detail['contacts'][0]['name'], '')
        self.assertEqual(detail['contacts'][0]['email'], email)

    def test_auto_intake_requires_bound_mailbox_and_independent_reuse_evidence(self):
        mail = {'actor_userid': 'nep', 'mailbox': 'sales@example.test',
                'direction': 'outbound', 'event_kind': 'sent', 'sent_at': datetime.now(timezone.utc),
                'customer_id': None, 'business_lead_id': None, 'lead_id': None,
                'message_id': 'id', 'body_text': 'Contact Acme', 'subject': '',
                'recipient_emails': ['buyer@acme.test'], 'sender_email': 'sales@example.test'}
        for bound, message in [('other@example.test', '绑定邮箱'), ('sales@example.test', '独立邮箱证据')]:
            with self.subTest(bound=bound):
                service, principal, cursor = self.service(
                    [{'is_active': True}, mail],
                    [[{'scope': 'write_own'}], [{'id': 9, 'screening_id': 'LS-9', 'contact_email': None}]])
                with patch('app.screening.intake_service.authorize_mail', return_value=bound):
                    with self.assertRaisesRegex(ValueError, message):
                        service.auto_create_from_mail(principal, 897, company_name='Acme',
                            company_quote='Contact Acme', contact_name='Buyer', contact_email='buyer@acme.test')
                self.assertFalse(any('INSERT' in call.args[0] for call in cursor.execute.call_args_list))

    def test_revoked_user(self):
        with self.assertRaises(HTTPException):
            ScreeningIntakeService._locked_authorization(Cursor({'is_active':False},[{'scope':'write_own'}]),'nep')

    def test_revoked_grant(self):
        with self.assertRaises(HTTPException):
            ScreeningIntakeService._locked_authorization(Cursor({'is_active':True},[{'scope':'read_all'}]),'nep')

    def test_permission_recheck_requires_only_select(self):
        cur=Cursor({'is_active':True},[{'scope':'write_own'}])
        ScreeningIntakeService._locked_authorization(cur,'nep')
        self.assertEqual(len(cur.calls),2)
        self.assertTrue(all('FOR SHARE' not in statement for statement,_ in cur.calls))

    def service(self,ones,many):
        principal=Principal('nep',None,'Nep',frozenset({('ai_crm','write_own')}))
        conn,cur=MagicMock(),MagicMock()
        conn.__enter__.return_value=conn
        conn.cursor.return_value.__enter__.return_value=cur
        cur.fetchone.side_effect=ones;cur.fetchall.side_effect=many
        service=ScreeningIntakeService(connect=lambda:conn,principal_loader=lambda _:principal)
        return service,principal,cur

    def test_duplicate_confirmation_no_insert(self):
        s,p,c=self.service([{'is_active':True},{'payload':{'target_kind':'ai_lead'},'state':'confirmed','result':{'created':1}}],[[{'scope':'write_own'}]])
        self.assertEqual(s.confirm(p,'ri.'+'a'*32)['state'],'already_confirmed')
        self.assertFalse(any('INSERT' in x.args[0] for x in c.execute.call_args_list))

    def test_expired_confirmation_no_insert(self):
        s,p,c=self.service([{'is_active':True},{'payload':{'target_kind':'ai_lead'},'state':'pending','expires_at':datetime.now(timezone.utc)-timedelta(seconds=1)}],[[{'scope':'write_own'}]])
        with self.assertRaisesRegex(ValueError,'过期'):s.confirm(p,'ri.'+'a'*32)
        self.assertFalse(any('INSERT' in x.args[0] for x in c.execute.call_args_list))

    def test_wrong_target_confirmation_no_insert(self):
        s,p,c=self.service([{'is_active':True},{'payload':{'target_kind':'mail_prospect'},'state':'pending'}],[[{'scope':'write_own'}]])
        with self.assertRaises(ValueError):s.confirm(p,'ri.'+'a'*32)
        self.assertFalse(any('INSERT' in x.args[0] for x in c.execute.call_args_list))

    def test_model_cannot_supply_legacy_snapshot(self):
        s,p,c=self.service([],[])
        with self.assertRaisesRegex(ValueError,'迁移身份'):s.preview(p,[{'company_name':'Example','legacy':{'prospect_id':1}}])
        c.execute.assert_not_called()


if __name__=='__main__':unittest.main()
