"""Synthetic principals and in-memory collaborators; no environment, DB or IMAP."""
import hashlib
import unittest
from unittest.mock import Mock

from fastapi import HTTPException
from pydantic import ValidationError
from app.access_control import Principal


class SalesLeadTests(unittest.TestCase):
    def setUp(self):
        from app.leads.service import LeadService
        self.p = Principal('actor-a', 'crm-a', 'A', frozenset({('crm','read_own'),('crm','write_own')}))
        self.store = Mock()
        self.service = LeadService(self.store, lambda uid: self.p)
        self.data = dict(action='ensure',company_name='  Alpha   Labs ',email='BUYER@Example.test',
                         contact_name='Buyer',website='https://www.example.test/about',source='user supplied')

    def test_registration_normalizes_without_claiming_independent_verification(self):
        self.store.ensure.return_value = dict(stage='lead_ready',target_kind='business_lead',target_id=7)
        result = self.service.handle(self.p, self.data)
        data = self.store.propose_registration.call_args.args[1]
        self.assertEqual(data['company_name'],'Alpha Labs')
        self.assertEqual(data['name_key'],'alpha labs')
        self.assertEqual(data['email'],'buyer@example.test')
        self.assertEqual(data['website_host'],'www.example.test')
        self.assertNotIn('verified',data)
        self.assertEqual(result['business_stage'],'registration_review')

    def test_identity_and_unknown_fields_are_rejected(self):
        for extra in ({'owner':'crm-b'},{'verified':True},{'actor_userid':'b'}):
            with self.subTest(extra=extra), self.assertRaises(ValidationError):
                self.service.handle(self.p,{**self.data,**extra})
        self.store.ensure.assert_not_called()

    def test_missing_ownership_or_write_permission_never_reaches_store(self):
        for p in (Principal('a',None,'A',self.p.permissions), Principal('a','crm-a','A',frozenset())):
            with self.subTest(p=p), self.assertRaises(HTTPException):
                self.service.handle(p,self.data)
        self.store.ensure.assert_not_called()

    def test_untrusted_names_urls_and_addresses_do_not_reach_db(self):
        for change in ({'email':'a@test\r\nBcc: victim@test'}, {'email':'bad'}, {'company_name':' '},
                       {'website':'file:///etc/passwd'}, {'website':'https://user:pass@example.test'}):
            with self.subTest(change=change), self.assertRaises((ValueError,ValidationError)):
                self.service.handle(self.p,{**self.data,**change})
        self.store.ensure.assert_not_called()

    def test_registration_confirmation_reloads_and_uses_frozen_preview(self):
        self.store.confirm_registration.return_value = dict(stage='needs_review')
        result = self.service.confirm(self.p,'lc.intake.synthetic')
        self.assertEqual(result['business_stage'],'needs_review')
        self.store.ensure.assert_not_called()
        self.store.confirm_registration.assert_called_once_with(self.p,hashlib.sha256(b'lc.intake.synthetic').hexdigest())

    def test_conversion_has_expiring_server_preview_and_separate_confirmation(self):
        self.store.propose_conversion.return_value=dict(company_name='Alpha',contact_count=1)
        result = self.service.handle(self.p,dict(action='convert',lead_id=7,reason='明确采购需求'))
        self.assertEqual(result['type'],'confirmation')
        self.assertTrue(result['confirmation_token'].startswith('lc.'))
        args = self.store.propose_conversion.call_args.args
        self.assertEqual(args[:3],(self.p,7,'明确采购需求'))
        self.assertEqual(args[3],hashlib.sha256(result['confirmation_token'].encode()).hexdigest())
        self.store.convert.assert_not_called()
        self.store.convert.return_value=dict(customer_id=12)
        result = self.service.confirm(self.p,result['confirmation_token'])
        self.assertEqual(result['business_stage'],'converted')
        self.assertEqual(result['data']['customer_id'],12)

    def test_confirmation_reloads_permissions(self):
        self.service.principal_loader=lambda uid:Principal(uid,'crm-a','A',frozenset())
        with self.assertRaises(HTTPException): self.service.confirm(self.p,'lc.synthetic')
        self.store.convert.assert_not_called()

    def test_actions_do_not_silently_ignore_fields(self):
        for data in (dict(action='search',email='x@y.test'),dict(action='convert',lead_id=1,reason=''),
                     {**self.data,'lead_id':9}):
            with self.subTest(data=data), self.assertRaises((ValueError,ValidationError)):
                self.service.handle(self.p,data)

    def test_email_must_fit_existing_crm_contact_column(self):
        self.store.ensure.return_value=dict(stage='lead_ready',target_kind='business_lead',target_id=7)
        with self.assertRaises(ValidationError):
            self.service.handle(self.p,{**self.data,'email':'a'*245+'@example.test'})


class DuplicateDecisionTests(unittest.TestCase):
    def setUp(self):
        self.p=Principal('actor-a','crm-a','A',frozenset({('crm','read_own'),('crm','write_own')}))
        self.data={'company_name':'Alpha Labs','name_key':'alpha labs','email':'buyer@alpha.test'}

    def test_same_email_different_subject_or_shared_domain_is_not_merged(self):
        from app.leads.store import decide
        for name in ('Other Labs','Alpha Labs Inc'):
            result=decide(self.p,self.data,[dict(kind='business_lead',id=1,owner='crm-a',name=name)])
            self.assertEqual(result['stage'],'needs_review')

    def test_other_owner_missing_owner_and_blocked_are_minimal_conflicts(self):
        from app.leads.store import decide
        for owner,blocked in (('crm-b',False),(None,False),('crm-a',True)):
            match=dict(kind='customer',id=999,owner=owner,name='Alpha Labs',blocked=blocked)
            self.assertEqual(decide(self.p,self.data,[match]),dict(stage='needs_review'))

    def test_own_target_reused_but_ambiguous_targets_block(self):
        from app.leads.store import decide
        lead=dict(kind='business_lead',id=7,owner='crm-a',name='Alpha Labs',email_match=True)
        self.assertEqual(decide(self.p,self.data,[lead]),dict(stage='lead_ready',target_kind='business_lead',target_id=7))
        self.assertEqual(decide(self.p,self.data,[lead,{**lead,'id':8}]),dict(stage='needs_review'))

    def test_company_name_alone_is_not_entity_identity(self):
        from app.leads.store import decide
        lead=dict(kind='business_lead',id=7,owner='crm-a',name='Alpha Labs',email_match=False,host_match=False)
        self.assertEqual(decide(self.p,self.data,[lead]),dict(stage='needs_review'))

    def test_intake_receives_resolved_id_instead_of_repeating_raw_name_lookup(self):
        from app.leads.store import guard_customer_intake
        cur=Mock()
        match=dict(kind='customer',id=42,owner='crm-a',name='Alpha Labs',email_match=True)
        from unittest.mock import MagicMock,patch
        cur.connection.cursor.return_value=MagicMock()
        with patch('app.leads.store.find_matches',return_value=([match],[])):
            self.assertEqual(guard_customer_intake(cur,self.p,' Alpha   Labs ','buyer@alpha.test'),42)

    def test_mapped_screening_suppression_is_not_discarded(self):
        from app.leads.store import find_matches
        cur=Mock()
        lead=dict(id=7,name='Alpha Labs',owner='crm-a',blocked=False,status='active',screening_id=20,candidate_id=None,customer_id=None)
        cur.fetchall.side_effect=[[lead],[],[dict(id=20,company_name='Alpha Labs',contact_email='buyer@alpha.test',
            outreach_owner_userid='actor-a',do_not_contact=True)],[],[]]
        self.assertEqual(find_matches(cur,self.p,self.data),(None,[]))


if __name__ == '__main__': unittest.main()

class IncompleteLeadPreviewTests(unittest.TestCase):
    def test_company_only_is_reviewable_without_writing(self):
        from app.leads.service import LeadService
        store=Mock()
        p=Principal('a','a','A',frozenset({('crm','write_own')}))
        result=LeadService(store).handle(p,{'action':'ensure','company_name':'AmpleRx'})
        self.assertEqual(result['business_stage'],'registration_review')
        self.assertIn('email',result['missing_fields'])
        self.assertEqual(result['preview']['company_name'],'AmpleRx')
        store.ensure.assert_not_called()

    def test_source_and_reason_are_preserved_in_incomplete_preview(self):
        from app.leads.service import LeadService
        store=Mock()
        p=Principal('a','a','A',frozenset({('crm','write_own')}))
        result=LeadService(store).handle(p,{'action':'ensure','company_name':'iRemedy','source':'sheet / row 2','reason':'用户要求录入'})
        self.assertEqual(result['preview']['source'],'sheet / row 2')
        self.assertEqual(result['preview']['reason'],'用户要求录入')
        store.ensure.assert_not_called()

class RegistrationPersistenceTests(unittest.TestCase):
    def test_confirmation_result_is_reused_without_second_write(self):
        from datetime import datetime, timezone, timedelta
        from unittest.mock import MagicMock, patch
        from app.leads.store import LeadStore
        p=Principal('a','sales-a','A',frozenset({('crm','write_own')}))
        db=MagicMock()
        cur=db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        row=dict(salesperson_userid='sales-a',expires_at=datetime.now(timezone.utc)+timedelta(minutes=5),payload={'company_name':'Synthetic'},result=None)
        cur.fetchone.return_value=row
        store=LeadStore()
        with patch('app.leads.store.get_connection',db),patch.object(store,'_ensure',return_value={'stage':'lead_ready','target_id':7}) as write:
            result=store.confirm_registration(p,'digest')
            self.assertEqual(result['target_id'],7)
            row['result']=result
            self.assertEqual(store.confirm_registration(p,'digest'),result)
            write.assert_called_once()

    def test_changed_sales_mapping_rejects_old_preview(self):
        from unittest.mock import MagicMock, patch
        from app.leads.store import LeadStore
        p=Principal('a','new-sales','A',frozenset({('crm','write_own')}))
        db=MagicMock()
        cur=db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value={'salesperson_userid':'old-sales'}
        store=LeadStore()
        with patch('app.leads.store.get_connection',db),patch.object(store,'_ensure') as write:
            with self.assertRaises(HTTPException):store.confirm_registration(p,'digest')
            write.assert_not_called()

class DuplicateNoticeTests(unittest.TestCase):
    def test_owner_suppresses_followup_and_private_fields(self):
        from app.leads.store import duplicate_notice
        result=duplicate_notice({'owner':'sales-b','owner_name':'张三','has_outbound':True,'has_inbound':True,'email':'private','id':7})
        self.assertEqual(result,{'message':'该公司已存在。','owner':'张三'})

    def test_missing_display_name_is_still_assigned(self):
        from app.leads.store import duplicate_notice
        self.assertEqual(duplicate_notice({'owner':'sales-b','owner_name':'','has_outbound':True}),{'message':'该公司已存在。','owner':'负责人姓名未配置'})

    def test_unassigned_only_exposes_recorded_summary(self):
        from app.leads.store import duplicate_notice
        self.assertEqual(duplicate_notice({'owner':None,'owner_name':'','has_outbound':True,'has_inbound':False})['followup'],'已记录触达，暂未记录回复')
        self.assertNotIn('followup',duplicate_notice({'owner':None,'owner_name':'历史姓名','has_outbound':True}))

class DuplicateConfirmationTests(unittest.TestCase):
    def test_confirmation_is_separate_read_and_reloads_permissions(self):
        from app.leads.service import LeadService
        p=Principal('a','sales-a','A',frozenset({('crm','write_own')}))
        store=Mock()
        store.confirm_duplicate.return_value={'message':'该公司已存在。','owner':'张三'}
        service=LeadService(store,lambda uid:p)
        result=service.handle(p,{'action':'confirm_duplicate','preview_token':'lc.intake.synthetic','candidate_ref':'opaque'})
        self.assertEqual(result['data']['owner'],'张三')
        store.ensure.assert_not_called()
        store.confirm_duplicate.assert_called_once_with(p,hashlib.sha256(b'lc.intake.synthetic').hexdigest(),'opaque')

    def test_duplicate_confirmation_rejects_revoked_principal(self):
        from app.leads.service import LeadService
        p=Principal('a','sales-a','A',frozenset({('crm','write_own')}))
        store=Mock()
        service=LeadService(store,lambda uid:Principal(uid,'sales-a','A',frozenset()))
        with self.assertRaises(HTTPException):
            service.handle(p,{'action':'confirm_duplicate','preview_token':'lc.intake.synthetic','candidate_ref':'opaque'})
        store.confirm_duplicate.assert_not_called()

class CandidateScopeTests(unittest.TestCase):
    def test_candidate_reference_cannot_select_arbitrary_company(self):
        from datetime import datetime, timezone, timedelta
        from unittest.mock import MagicMock,patch
        from app.leads.store import LeadStore
        p=Principal('a','sales-a','A',frozenset({('crm','write_own')}))
        db=MagicMock()
        cur=db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value=dict(salesperson_userid='sales-a',expires_at=datetime.now(timezone.utc)+timedelta(minutes=5),payload={'duplicate_candidates':{}})
        with patch('app.leads.store.get_connection',db):
            with self.assertRaises(HTTPException) as error:LeadStore().confirm_duplicate(p,'digest','other-preview-ref')
            self.assertEqual(error.exception.status_code,404)
            self.assertEqual(cur.execute.call_count,1)
            self.assertIn('actor_userid=%s',cur.execute.call_args.args[0])
