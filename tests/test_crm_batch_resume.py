import unittest
from copy import deepcopy
from unittest.mock import Mock
from app.access_control import Principal
from app.crm.batch import BatchService

class MemoryStore:
    def __init__(self,count):self.row={'state':'review','items':[{'row':i+1,'token':f'ci.{i}','preview':{},'result':None} for i in range(count)]}
    def load(self,p,b):return deepcopy(self.row)
    def state(self,p,b,state):self.row['state']=state
    def approve(self,p,b,scope_hash,include_company_only):
        self.row['state']='approved'
        for item in self.row['items']:
            state=item.get('review_state','ok' if item['token'] else 'fixable')
            item['approved']=item.get('approved',False) or state=='ok' or (include_company_only and state=='confirmable')
    def result(self,p,b,index,result):self.row['items'][index]['result']=result
    def run_item(self,p,b,index,execute,expected_scope_hash=None):
        if self.row['state']!='approved' or self.row['items'][index]['result'] is not None:return False
        self.row['items'][index]['result']=execute(self.row['items'][index]['token'])
        return True

class BatchResumeTests(unittest.TestCase):
    def setUp(self):self.p=Principal('a','a','A',frozenset({('crm','write_own')}))
    def test_bounded_confirm_and_resume_skip_completed(self):
        store=MemoryStore(12);intake=Mock();intake.confirm.return_value={'status':'pg_saved'}
        service=BatchService(store,intake)
        with self.assertRaises(ValueError):service.handle(self.p,'resume','batch','request')
        first=service.handle(self.p,'confirm','batch','request')
        self.assertTrue(first['has_more']);self.assertEqual(intake.confirm.call_count,10)
        last=service.handle(self.p,'resume','batch','request')
        self.assertFalse(last['has_more']);self.assertEqual(intake.confirm.call_count,12)
        service.handle(self.p,'resume','batch','request')
        self.assertEqual(intake.confirm.call_count,12)
        self.assertTrue(all('token' not in row for row in last['items']))
    def test_unknown_outcome_reuses_same_confirmation(self):
        store=MemoryStore(1);intake=Mock();intake.confirm.side_effect=[RuntimeError('postcommit disconnect'),{'status':'pg_saved'}]
        service=BatchService(store,intake)
        self.assertTrue(service.handle(self.p,'confirm','batch','r')['has_more'])
        self.assertFalse(service.handle(self.p,'resume','batch','r')['has_more'])
        self.assertEqual([call.args[1] for call in intake.confirm.call_args_list],['ci.0','ci.0'])
    def test_cancelled_batch_does_not_restart(self):
        store=MemoryStore(1);intake=Mock();service=BatchService(store,intake)
        service.handle(self.p,'cancel','batch','r')
        with self.assertRaises(ValueError):service.handle(self.p,'resume','batch','r')
        intake.confirm.assert_not_called()

class BatchLockTests(unittest.TestCase):
    def test_cancelled_row_checked_under_lock_never_executes(self):
        from unittest.mock import MagicMock,patch
        from app.crm.batch import BatchStore
        db=MagicMock();cur=db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value={'salesperson_userid':'a','state':'cancelled','items':[{'row':1,'preview':{},'token':'ci.0','result':None}]}
        from app.crm.batch import immutable_scope
        cur.fetchone.return_value['scope_hash']=immutable_scope(cur.fetchone.return_value['items'])
        execute=Mock();p=Principal('a','a','A',frozenset({('crm','write_own')}))
        with patch('app.crm.batch.get_connection',db):
            self.assertFalse(BatchStore().run_item(p,'batch',0,execute))
        self.assertIn('FOR UPDATE',cur.execute.call_args.args[0]);execute.assert_not_called()

class BatchScopeTests(unittest.TestCase):
    def test_changed_database_item_is_rejected_before_execution(self):
        from app.crm.batch import BatchStore,immutable_scope
        from unittest.mock import MagicMock,patch
        items=[{'row':1,'preview':{'customer':{'customer_name':'Original'}},'token':'ci.original','result':None}]
        original=immutable_scope(items)
        items[0]['preview']['customer']['customer_name']='Replaced'
        db=MagicMock();cur=db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value={'salesperson_userid':'a','state':'approved','items':items,'scope_hash':original}
        p=Principal('a','a','A',frozenset({('crm','write_own')}));execute=Mock()
        with patch('app.crm.batch.get_connection',db):
            with self.assertRaises(ValueError):BatchStore().run_item(p,'batch',0,execute)
        execute.assert_not_called()

class BatchPartialPreviewTests(unittest.TestCase):
    def test_invalid_row_is_reported_without_blocking_valid_row(self):
        import uuid
        from app.crm.batch import BatchPreview,BatchService
        store=MemoryStore(0)
        def create(p,b,items):store.row={'state':'review','items':items}
        store.create=create
        intake=Mock();intake.preview.return_value={'confirmation_token':'ci.valid','preview':{'customer':{'customer_name':'Valid','status':'新线索'}}}
        data=BatchPreview.model_validate({'request_key':str(uuid.uuid4()),'items':[{'customer':{'customer_name':'Valid'}},{'contact':{'contact_name':'Missing parent'}}]})
        p=Principal('a','a','A',frozenset({('crm','write_own')}))
        result=BatchService(store,intake).preview(p,data)
        self.assertEqual(result['items'][1]['result']['status'],'needs_review')
        self.assertIsNone(result['items'][0]['result'])
        intake.preview.assert_called_once()
