"""Unlinked mail history and linked CRM ownership are evaluated separately."""
import unittest
from unittest.mock import Mock,patch
from app.access_control import Principal
from app.leads.store import find_matches,decide

class OrphanHistoryPolicyTests(unittest.TestCase):
    def setUp(self):
        self.sales=Principal('actor-a','sales-a','A',frozenset({('crm','write_own')}))
        self.admin=Principal('admin-a','sales-admin','Admin',frozenset({('crm','admin')}))
        self.data={'name_key':'example','email':'buyer@example.test'}
    def query(self,p,actor,target=None,matches=None):
        cur=Mock();cur.fetchall.side_effect=[[],matches or [],[],[],[{'actor_userid':actor,'lead_id':None,'customer_id':target,'business_lead_id':None}]]
        with patch('app.leads.store.canonical',side_effect=lambda cur,kind,target:(kind,target)):
            return find_matches(cur,p,self.data)
    def test_sales_can_create_for_own_unlinked_history(self):
        self.assertEqual(self.query(self.sales,'actor-a'),([],[]))
    def test_sales_can_create_for_other_unlinked_sender(self):
        self.assertEqual(self.query(self.sales,'actor-b'),([],[]))
    def test_admin_can_create_for_other_unlinked_history(self):
        self.assertEqual(self.query(self.admin,'actor-b'),([],[]))
    def test_admin_still_cannot_ignore_another_linked_target(self):
        self.assertEqual(self.query(self.admin,'actor-b',42),(None,[]))
    def test_admin_can_resolve_matching_customer_without_reassigning(self):
        matches=[{'id':42,'kind':'customer','name':'example','owner':'sales-b','blocked':False,'email_match':True}]
        self.assertEqual(self.query(self.admin,'actor-b',42,matches),(matches,[]))
        self.assertEqual(decide(self.admin,self.data,matches)['stage'],'customer_ready')
        self.assertEqual(decide(self.sales,self.data,matches)['stage'],'needs_review')
    def test_admin_still_obeys_do_not_contact(self):
        row={'id':42,'kind':'customer','name':'example','owner':'sales-b','blocked':True,'email_match':True}
        self.assertEqual(decide(self.admin,self.data,[row])['stage'],'needs_review')

class HistoryDiagnosticsTests(unittest.TestCase):
    def test_sales_read_all_does_not_grant_cross_owner_write(self):
        p=Principal('a','s-a','A',frozenset({('crm','read_all'),('crm','write_own')}))
        cur=Mock();cur.fetchall.side_effect=[[],[],[],[],[{'actor_userid':'b','customer_id':42}]]
        details={}
        self.assertEqual(find_matches(cur,p,{'name_key':'example','email':'buyer@example.test'},diagnostics=details),(None,[]))
        self.assertEqual(details['code'],'history_owner_conflict')
        self.assertIn('管理员',details['message'])
    def test_guard_exposes_specific_safe_reason(self):
        from unittest.mock import MagicMock
        from app.leads.store import guard_customer_intake,IntakeConflictError
        p=Principal('a','s-a','A',frozenset({('crm','write_own')}))
        cur=MagicMock()
        def blocked(reader,principal,data,diagnostics=None):
            diagnostics.update(code='history_owner_conflict',message='该邮箱已有其他人员的历史邮件，请CRM管理员处理。')
            return None,[]
        with patch('app.leads.store.find_matches',side_effect=blocked):
            with self.assertRaisesRegex(IntakeConflictError,'历史邮件'):guard_customer_intake(cur,p,'Example','buyer@example.test')

class ExistingLeadIntakeTests(unittest.TestCase):
    def test_an_existing_mail_lead_requires_conversion_not_a_second_customer(self):
        from unittest.mock import MagicMock
        from app.leads.store import guard_customer_intake,IntakeConflictError
        p=Principal('a','s-a','A',frozenset({('crm','write_own')}))
        lead={'kind':'business_lead','id':12,'name':'Example','owner':'s-a','blocked':False,'email_match':True}
        with patch('app.leads.store.find_matches',return_value=([lead],[])):
            with self.assertRaisesRegex(IntakeConflictError,'已有销售线索'):guard_customer_intake(MagicMock(),p,'Example','buyer@example.test')

class RoutedIntakeTests(unittest.TestCase):
    def test_candidate_company_only_does_not_require_customer_only_override(self):
        from app.crm.operations import IntakePayload,intake_review_state
        payload=IntakePayload(destination='candidate',customer={'customer_name':'Example'})
        self.assertEqual(intake_review_state(payload),'ok')

    def test_sales_cannot_override_owner_even_with_write_all(self):
        from fastapi import HTTPException
        from app.crm.operations import IntakePayload,assigned_owner
        p=Principal('a','s-a','A',frozenset({('crm','write_all')}))
        payload=IntakePayload(destination='lead',customer={'customer_name':'Example'},owner_salesperson_id='s-b')
        with self.assertRaises(HTTPException):assigned_owner(Mock(),p,payload)
        cur=Mock()
        cur.fetchone.return_value=('B',)
        owner=assigned_owner(cur,Principal('a','s-a','A',frozenset({('crm','admin')})),payload)
        self.assertEqual((owner.userid,owner.salesperson_id,owner.display_name),('a','s-b','B'))

class CustomerReassignmentTests(unittest.TestCase):
    def test_reassignment_requires_crm_admin_even_when_assigning_self(self):
        from fastapi import HTTPException
        from app.crm.operations import IntakePayload, assigned_owner
        payload=IntakePayload(customer_id=42,owner_salesperson_id='sales-a')
        sales=Principal('actor-a','sales-a','A',frozenset({('crm','write_all')}))
        cur=Mock()
        with self.assertRaises(HTTPException):
            assigned_owner(cur,sales,payload)
        cur.execute.assert_not_called()

    def test_reassignment_updates_customer_and_preserves_prior_owner_in_result(self):
        from app.crm.operations import IntakePayload, write_routed
        payload=IntakePayload(customer_id=42,owner_salesperson_id='sales-b')
        owner=Principal('admin','sales-b','B',frozenset({('crm','admin')}))
        cur=Mock()
        cur.fetchone.return_value=('sales-a',)
        result=write_routed(cur,Mock(),owner,payload,'test-token')
        self.assertEqual(result['customer']['previous_owner'],'sales-a')
        self.assertEqual(result['customer']['owner_salesperson_id'],'sales-b')
        self.assertEqual(cur.execute.call_args.args[1],('sales-b','B',42))
