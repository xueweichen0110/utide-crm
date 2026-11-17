import unittest
from app.mail.sales_intake import assess_sales_mail

class SalesMailAssessmentTests(unittest.TestCase):
    def row(self,**changes):
        row={'actor_userid':'a','mailbox':'a@ours.test','sender_email':'a@ours.test','recipient_emails':['buyer@acme.test'],
             'direction':'outbound','subject':'Peptide supply','body_text':'Dear Acme Labs Team,\nWe supply peptides and can provide samples.','raw_data':{}}
        row.update(changes);return row
    def assess(self,row):return assess_sales_mail(row,{'ours.test'},{'peptide','peptides','肽'})
    def test_explicit_seller_and_company_are_eligible(self):
        result=self.assess(self.row());self.assertEqual(result['state'],'eligible');self.assertEqual(result['company_name'],'Acme Labs')
    def test_ads_and_notices_are_not_business_even_with_clear_company(self):
        for category in ['promotion','security_notice','failure_notice','auto_reply']:
            self.assertEqual(self.assess(self.row(raw_data={'mail_classification':category}))['state'],'excluded')
    def test_legacy_promotion_and_buyer_role_are_excluded(self):
        self.assertEqual(self.assess(self.row(body_text='Dear Acme Team,\nWe are looking to buy peptides. Please quote us.'))['state'],'excluded')
        self.assertEqual(self.assess(self.row(subject='Password reset',body_text='code 123'))['state'],'excluded')
    def test_unknown_internal_multiple_and_forwarded_do_not_create(self):
        for changes in [{'body_text':'Hello, thanks'},{'recipient_emails':['b@ours.test']},{'recipient_emails':['b@acme.test','c@other.test']},{'subject':'Fwd: peptide supply'}]:
            self.assertNotEqual(self.assess(self.row(**changes))['state'],'eligible')
    def test_missing_company_is_not_invented_from_domain(self):
        result=self.assess(self.row(body_text='We supply peptides and can send samples.'))
        self.assertEqual(result['state'],'sales_candidate');self.assertEqual(result['company_name'],'')
    def test_untrusted_from_cannot_assign_owner(self):
        self.assertEqual(self.assess(self.row(sender_email='spoof@other.test'))['state'],'needs_review')
    def test_incoming_mail_cannot_create_a_new_lead(self):
        self.assertNotEqual(self.assess(self.row(direction='inbound'))['state'],'eligible')

class SalesMailProcessingTests(unittest.TestCase):
    def test_disabled_does_not_read_db_or_mailbox(self):
        from unittest.mock import Mock,patch
        from app.mail.sales_intake import sync_sales_mail
        repo=Mock()
        with patch.dict('os.environ',{'UTIDE_MAIL_SALES_INTAKE_ENABLED':'0'}):
            self.assertEqual(sync_sales_mail('a',repository=repo)['state'],'disabled')
        repo.rows.assert_not_called()
    def test_existing_link_does_not_touch_current_owner_or_create_again(self):
        from unittest.mock import MagicMock,patch
        from app.mail.sales_intake import SalesMailRepository,VERSION
        from app.access_control import Principal
        p=Principal('a','sales-a','A',frozenset({('crm','write_own')}))
        row={'id':1,'raw_data':{},'customer_id':42,'actor_userid':'a','mailbox':'a@ours.test'}
        db=MagicMock();cur=db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value=row
        with patch('app.mail.sales_intake.get_connection',db),patch('app.mail.store.MailStore.target_snapshot',return_value={'blocked':False,'company_name':'Acme','addresses':['b@acme.test']}),patch('app.leads.store.LeadStore._ensure') as create:
            result=SalesMailRepository().process(p,row['mailbox'],row,lambda r:{'state':'eligible','email':'b@acme.test','company_name':'Acme'})
        create.assert_not_called();self.assertEqual(result['state'],'linked')
        sql=' '.join(call.args[0] for call in cur.execute.call_args_list)
        self.assertNotIn('salesperson_userid',sql)
        self.assertNotIn('UPDATE customers',sql)
        cur.fetchone.return_value={**row,'raw_data':{'sales_intake':{'version':VERSION,'state':'linked'}}}
        with patch('app.mail.sales_intake.get_connection',db):
            self.assertEqual(SalesMailRepository().process(p,row['mailbox'],row,lambda r:self.fail('duplicate processing'))['state'],'already_processed')
    def test_non_sales_existing_customer_mail_does_not_count_as_followup(self):
        from app.mail.engagement import business
        self.assertFalse(business({'customer_id':42,'raw_data':{'sales_intake':{'state':'excluded'}}}))

class SalesMailServiceTests(unittest.TestCase):
    def test_dry_run_cannot_create_and_authority_is_rechecked(self):
        from unittest.mock import Mock,patch
        from app.access_control import Principal
        from app.mail.sales_intake import sync_sales_mail
        p=Principal('a','s-a','A',frozenset({('crm','write_own')}))
        repo=Mock();repo.rows.return_value=[{'id':1,'direction':'outbound','sender_email':'a@ours.test','mailbox':'a@ours.test','recipient_emails':['b@acme.test'],'subject':'Peptide supply','body_text':'Dear Acme Team,\nWe supply peptides.','raw_data':{}}]
        env={'UTIDE_MAIL_SALES_INTAKE_ENABLED':'1','UTIDE_MAIL_SALES_INTAKE_USERS':'a','UTIDE_MAIL_SALES_INTAKE_SINCE':'2026-01-01T00:00:00+08:00','UTIDE_MAIL_SALES_PRODUCT_TERMS':'peptides'}
        with patch.dict('os.environ',env),patch('app.mail.sales_intake.load_principal',return_value=p) as fresh,patch('app.mail.sales_intake.authorize_mail',return_value='a@ours.test'),patch('app.mail.sales_intake.account_configs',return_value={'a':{'address':'a@ours.test'}}):
            result=sync_sales_mail('a',dry_run=True,repository=repo)
        self.assertEqual(result['counts'],{'eligible':1});repo.process.assert_not_called();self.assertEqual(fresh.call_count,2)
    def test_initial_owner_conflict_does_not_create_even_for_admin(self):
        from unittest.mock import MagicMock,patch
        from app.access_control import Principal
        from app.mail.sales_intake import SalesMailRepository
        p=Principal('a','a','A',frozenset({('crm','admin')}))
        row={'id':1,'raw_data':{},'actor_userid':'a','mailbox':'a@ours.test'}
        db=MagicMock();cur=db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchone.side_effect=[row,{'exists':1}]
        with patch('app.mail.sales_intake.get_connection',db),patch('app.mail.store.MailStore.match',return_value=(None,None)),patch('app.leads.store.LeadStore._ensure') as create:
            result=SalesMailRepository().process(p,row['mailbox'],row,lambda r:{'state':'eligible','email':'b@acme.test','company_name':'Acme'})
        create.assert_not_called();self.assertEqual(result['state'],'needs_review');self.assertIn('负责人',result['reason'])

class ExistingTargetGuardTests(unittest.TestCase):
    def test_blocked_or_different_company_cannot_take_the_shortcut(self):
        from app.mail.sales_intake import existing_target_problem
        snapshot={'blocked':False,'company_name':'OldCo','addresses':['b@acme.test']}
        self.assertIn('公司',existing_target_problem(snapshot,'NewCo','b@acme.test'))
        self.assertIn('禁止',existing_target_problem({**snapshot,'blocked':True},'OldCo','b@acme.test'))
        self.assertIn('邮箱',existing_target_problem(snapshot,'OldCo','different@acme.test'))
        self.assertIsNone(existing_target_problem(snapshot,' oldco ','b@acme.test'))

class SalesCreationTests(unittest.TestCase):
    def test_new_lead_uses_shared_registration_and_associates_only_this_mail(self):
        from unittest.mock import MagicMock,patch
        from app.mail.sales_intake import SalesMailRepository
        from app.access_control import Principal
        p=Principal('a','s-a','A',frozenset({('crm','write_own')}))
        row={'id':7,'raw_data':{},'actor_userid':'a','mailbox':'a@ours.test'}
        db=MagicMock();cur=db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchone.side_effect=[row,None];cur.rowcount=1
        with patch('app.mail.sales_intake.get_connection',db),patch('app.mail.store.MailStore.match',return_value=(None,None)),patch('app.leads.store.LeadStore._ensure',return_value={'stage':'lead_ready','target_kind':'business_lead','target_id':12}) as register:
            result=SalesMailRepository().process(p,row['mailbox'],row,lambda r:{'state':'eligible','email':'b@acme.test','company_name':'Acme'})
        self.assertEqual(result['state'],'linked');self.assertEqual(result['target_id'],12)
        self.assertEqual(register.call_args.args[2],p)
        self.assertEqual(register.call_args.args[3]['source'],'mail_history:7')
        updates=[call for call in cur.execute.call_args_list if 'SET business_lead_id=' in call.args[0]]
        self.assertEqual(updates[0].args[1],(12,7,'a','a@ours.test'))
        self.assertIn('customer_id IS NULL',updates[0].args[0])
    def test_retry_can_only_requeue_selected_own_pending_rows(self):
        from unittest.mock import MagicMock,patch
        from app.mail.sales_intake import SalesMailRepository
        from app.access_control import Principal
        p=Principal('a','s-a','A',frozenset({('crm','write_own')}));db=MagicMock()
        cur=db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchall.return_value=[{'id':7}]
        with patch('app.mail.sales_intake.get_connection',db):
            self.assertEqual(SalesMailRepository().retry(p,'a@ours.test',[7]),[7])
        sql,params=cur.execute.call_args_list[0].args
        self.assertIn("state'='needs_review'",sql);self.assertEqual(params,([7],'a','a@ours.test'))

class HistoricalReplyTests(unittest.TestCase):
    def test_reuses_bounded_owner_scoped_thread_reconciliation(self):
        from unittest.mock import MagicMock,patch
        from app.access_control import Principal
        from app.mail.sales_intake import SalesMailRepository
        p=Principal('a','s-a','A',frozenset({('crm','write_own')}));db=MagicMock()
        with patch('app.mail.sales_intake.get_connection',db),patch('app.mail.sync.reconcile_threads') as reconcile:
            SalesMailRepository().reconcile(p,'a@ours.test')
        self.assertEqual(reconcile.call_count,1)
        self.assertEqual(reconcile.call_args.args[1:3],(p,'a@ours.test'))

class SignatureNoiseTests(unittest.TestCase):
    def test_product_signature_alone_cannot_turn_supplier_correspondence_into_a_lead(self):
        from app.mail.sales_intake import assess_sales_mail
        row={'direction':'outbound','sender_email':'a@ours.test','mailbox':'a@ours.test','recipient_emails':['supplier@acme.test'],
             'subject':'Thanks for catalogue','body_text':'Dear Acme Team,\nThank you for the catalogue.\nBest regards,\nWe supply peptides.','raw_data':{}}
        self.assertNotEqual(assess_sales_mail(row,{'ours.test'},{'peptides'})['state'],'eligible')
