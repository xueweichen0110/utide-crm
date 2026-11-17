import unittest
import uuid
from unittest.mock import Mock
from app.access_control import Principal
from app.crm.batch import BatchService, BatchPreview

class PreviewErrorsTests(unittest.TestCase):
    def test_unknown_contact_field_identifies_field_and_correction(self):
        p=Principal('a','a','A',frozenset({('crm','write_own')}))
        store=Mock(); captured={}
        def create(p,b,items): captured.update(state='review',items=items)
        store.create.side_effect=create
        store.load.side_effect=lambda p,b:captured
        data=BatchPreview(request_key=uuid.uuid4(),items=[{'customer':{'customer_name':'Example'},'contact':{'contact_name':'Ann','title':'CEO'}}])
        row=BatchService(store,Mock()).preview(p,data)['items'][0]
        self.assertEqual(row['review_state'],'fixable')
        self.assertIn('title',row['result']['message'])
        self.assertIn('position',row['result']['message'])
        self.assertIsNone(row.get('token'))

class ApprovalRangeTests(unittest.TestCase):
    def test_new_company_without_contact_requires_explicit_choice(self):
        from app.crm.operations import IntakePayload, intake_review_state
        self.assertEqual(intake_review_state(IntakePayload(customer={'customer_name':'A'})), 'confirmable')
        self.assertEqual(intake_review_state(IntakePayload(customer={'customer_name':'A'},contact={'contact_name':'Buyer'})), 'ok')
        self.assertEqual(intake_review_state(IntakePayload(customer_id=12,activity={'raw_text':'Meeting'})), 'ok')
        self.assertEqual(intake_review_state(IntakePayload(customer={'customer_name':'A'}),{'state':'ok','items':[{}]}), 'duplicate')

    def test_scope_covers_state_but_not_execution_approval(self):
        from app.crm.batch import immutable_scope
        row={'row':1,'preview':{},'token':'ci.1','review_state':'confirmable','approved':False}
        original=immutable_scope([row])
        row['approved']=True
        self.assertEqual(original,immutable_scope([row]))
        row['review_state']='ok'
        self.assertNotEqual(original,immutable_scope([row]))

class BatchSelectionTests(unittest.TestCase):
    def test_confirm_then_explicit_company_choice_never_writes_blocked_rows(self):
        from tests.test_crm_batch_resume import MemoryStore
        store=MemoryStore(4)
        for item,state in zip(store.row['items'],['ok','confirmable','fixable','duplicate']):
            item['review_state']=state;item['approved']=False
            if state in ('fixable','duplicate'):
                item['token']=None;item['result']={'status':'needs_review'}
        intake=Mock();intake.confirm.return_value={'status':'pg_saved'}
        service=BatchService(store,intake)
        p=Principal('a','a','A',frozenset({('crm','write_own')}))
        first=service.handle(p,'confirm','batch','r')
        self.assertEqual(intake.confirm.call_count,1)
        self.assertFalse(first['has_more'])
        service.handle(p,'resume','batch','r')
        self.assertEqual(intake.confirm.call_count,1)
        service.handle(p,'confirm','batch','r',include_company_only=True)
        self.assertEqual(intake.confirm.call_count,2)
        self.assertEqual(intake.confirm.call_args.kwargs,{'include_company_only':True})
        service.handle(p,'confirm','batch','r',include_company_only=True)
        self.assertEqual(intake.confirm.call_count,2)

class SingleChoiceTests(unittest.TestCase):
    def test_company_without_contact_cannot_use_plain_confirm(self):
        from app.crm.operations import IntakeService
        from unittest.mock import MagicMock,patch
        from datetime import datetime,timedelta,timezone
        p=Principal('a','a','A',frozenset({('crm','write_own')}))
        db=MagicMock();cur=db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value=('a',{'customer':{'customer_name':'A'}},'new-customer',datetime.now(timezone.utc)+timedelta(minutes=5),None)
        with patch('app.crm.operations.apply_objects') as writer:
            with self.assertRaisesRegex(ValueError,'只录公司'):IntakeService(db,lambda uid:p).confirm(p,'ci.token','r')
            writer.assert_not_called()

    def test_objects_share_the_created_customer_id(self):
        from app.crm.operations import IntakePayload,apply_objects
        from unittest.mock import MagicMock,patch
        p=Principal('a','a','A',frozenset({('crm','write_own')}))
        payload=IntakePayload(customer={'customer_name':'A'},contact={'contact_name':'Buyer'},activity={'raw_text':'Meeting'},opportunity={'should_create_or_update':True,'product_name':'P'})
        cur=MagicMock();cur.fetchall.return_value=[]
        with patch('app.crm.operations.write_customer',return_value=(42,True)),patch('app.crm.operations.write_contact',return_value=(7,True)) as contact,patch('app.crm.operations.write_activity',return_value=8) as activity,patch('app.crm.operations.write_opportunity',return_value=(9,True)) as opportunity:
            apply_objects(cur,p,payload)
            self.assertEqual(contact.call_args.args[2],42)
            self.assertEqual(opportunity.call_args.args[2:4],(42,7))
            self.assertEqual(activity.call_args.args[2:5],(42,7,9))

class SameBatchFuzzyTests(unittest.TestCase):
    def test_only_successfully_created_siblings_are_excluded(self):
        from tests.test_crm_batch_resume import MemoryStore
        store=MemoryStore(3)
        intake=Mock()
        def confirm(p,token,request_id,**kwargs):
            expected=[] if token=='ci.0' else [101]
            self.assertEqual(kwargs.get('batch_customer_ids',[]),expected)
            return {'status':'pg_saved','objects':{'customer':{'id':101 if token=='ci.0' else 202,'created':token=='ci.0'}}}
        intake.confirm.side_effect=confirm
        p=Principal('a','a','A',frozenset({('crm','write_own')}))
        result=BatchService(store,intake).handle(p,'confirm','batch','r')
        self.assertEqual(intake.confirm.call_count,3)
        self.assertTrue(all(item['result'] for item in result['items']))

class BusinessReasonTests(unittest.TestCase):
    def test_duplicate_unavailable_expired_and_required_fields_are_distinct(self):
        from app.crm.errors import intake_error_message,intake_error_code
        from app.crm.operations import IntakePayload
        from pydantic import ValidationError
        samples=[('疑似重复客户，请查询公司名后选择已有客户编号；查不到请管理员核对','possible_duplicate','客户查询'),('查重服务暂不可用，请稍后重新预览；不是资料填写错误','duplicate_lookup_unavailable','管理员'),('预览过期，请重新核对','preview_expired','重新预览')]
        for raw,code,hint in samples:
            error=ValueError(raw)
            self.assertEqual(intake_error_code(error),code)
            self.assertIn(hint,intake_error_message(error))
        for payload,field in [({'customer':{}},'客户名称'),({'customer':{'customer_name':'A'},'contact':{'email':'secret@example.test'}},'联系人姓名')]:
            try:IntakePayload.model_validate(payload)
            except ValidationError as error:
                message=intake_error_message(error)
                self.assertIn('缺少'+field,message)
                self.assertNotIn('secret@example.test',message)
            else:self.fail('Missing mandatory field accepted')

class ReplayTests(unittest.TestCase):
    def test_repeated_preview_returns_original_batch_without_new_tokens(self):
        from app.crm.batch import BatchService,BatchPreview
        from unittest.mock import Mock
        import uuid
        p=Principal('a','a','A',frozenset({('crm','write_own')}))
        store=Mock();store.replay.return_value=True
        store.load.return_value={'state':'review','items':[]}
        intake=Mock()
        BatchService(store,intake).preview(p,BatchPreview(request_key=uuid.uuid4(),items=[{'customer':{'customer_name':'A'}}]))
        intake.preview.assert_not_called();store.create.assert_not_called()

class DurableSelectedRangeTests(unittest.TestCase):
    def approve(self,state,items,selected,include=False):
        from unittest.mock import MagicMock,patch
        from app.crm.batch import BatchStore,immutable_scope
        row={'state':state,'items':items,'salesperson_userid':'a'}
        row['scope_hash']=immutable_scope(items)
        connection=MagicMock()
        cursor=connection.__enter__.return_value.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value=row
        p=Principal('a','a','A',frozenset({('crm','write_own')}))
        with patch('app.crm.batch.get_connection',return_value=connection):
            BatchStore().approve(p,'batch',row['scope_hash'],include,selected)
        return items

    def test_legacy_unselected_rows_explicitly_unapproved(self):
        items=[dict(row=i,preview={},token='ci.x',result=None) for i in [1,2]]
        self.approve('review',items,[1])
        self.assertTrue(items[0]['approved'])
        self.assertFalse(items[1]['approved'])

    def test_legacy_approved_pending_rows_cannot_leak_into_new_selection(self):
        items=[dict(row=i,preview={},token='ci.x',result=None) for i in [1,2]]
        with self.assertRaisesRegex(ValueError,'其他已批准'):
            self.approve('approved',items,[1])

    def test_selected_company_only_does_not_approve_other_rows(self):
        items=[dict(row=i,preview={},token='ci.x',result=None,review_state=state)
               for i,state in [(1,'confirmable'),(2,'ok'),(3,'duplicate')]]
        self.approve('review',items,[1],True)
        self.assertTrue(items[0]['approved'])
        self.assertFalse(items[1]['approved'])
        self.assertFalse(items[2]['approved'])
