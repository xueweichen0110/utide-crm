"""Batch service + real customer/contact SQL writers; only the database driver is simulated."""
import secrets,unittest
from unittest.mock import patch
from app.crm.batch import BatchService,BatchPreview
from app.crm.operations import IntakePayload,apply_objects,intake_review_state
from app.access_control import Principal
from tests.test_crm_batch_resume import MemoryStore

class PairingCursor:
    def __init__(self):self.customers={};self.contacts={};self.one=None;self.cids=iter([101,700,3,50,900]+list(range(1201,1250)));self.tids=iter([41,8,100]+list(range(1401,1450)))
    def execute(self,sql,params):
        q=' '.join(sql.lower().split());self.one=None
        if q.startswith('insert into customers'):
            id=next(self.cids);self.customers[id]={'name':params[0]};self.one=(id,)
        elif q.startswith('insert into contacts'):
            id=next(self.tids);self.contacts[id]={'customer_id':params[0],'name':params[1],'email':params[4]};self.one=(id,)
        elif q.startswith('select id from contacts'):
            if 'lower(email)' in q:email,customer=params;name=None
            else:customer,name=params;email=None
            for id,row in self.contacts.items():
                if row['customer_id']==customer and ((email and row['email']==email) or (name and row['name'].lower()==name.lower())):self.one=(id,);break
        elif q.startswith('update customers') or q.startswith('update contacts'):pass
        else:raise AssertionError('Unhandled writer SQL: '+q)
    def fetchone(self):return self.one

class PairingIntake:
    def __init__(self,cursor):self.cursor=cursor;self.previews={};self.results={}
    def preview(self,p,payload):
        token='ci.'+secrets.token_hex(12);self.previews[token]=payload
        return {'confirmation_token':token,'review_state':intake_review_state(payload),'preview':payload.model_dump(mode='json',exclude_none=True)}
    def confirm(self,p,token,request_id,include_company_only=False,**kwargs):
        if token in self.results:return self.results[token]
        payload=self.previews[token]
        if payload.contact is None and not include_company_only:raise AssertionError('Company-only row not authorized')
        objects=apply_objects(self.cursor,p,payload)
        result={'status':'pg_saved','objects':objects};self.results[token]=result;return result

class PairingLifecycleTests(unittest.TestCase):
    def run_flow(self,count,include):
        import uuid
        p=Principal('test','test','Test',frozenset({('crm','write_own')}));cur=PairingCursor();store=MemoryStore(0)
        def create(p,b,items):store.row={'state':'review','items':items}
        store.create=create;service=BatchService(store,PairingIntake(cur))
        items=[{'customer':{'customer_name':f'客户-{i}'},**({'contact':{'contact_name':f'联系人-{i}'}} if i%2==0 else {})} for i in range(count)]
        service.preview(p,BatchPreview(request_key=uuid.uuid4(),items=items))
        with patch('app.leads.store.guard_customer_intake',return_value=None):
            result=service.handle(p,'confirm','batch','request',include_company_only=include)
            while result['has_more']:result=service.handle(p,'resume','batch','request')
            if not include:
                first_ids=set(cur.customers)
                result=service.handle(p,'confirm','batch','request',include_company_only=True)
                while result['has_more']:result=service.handle(p,'resume','batch','request')
                self.assertTrue(first_ids.issubset(cur.customers))
            service.handle(p,'confirm','batch','request',include_company_only=True)
        self.assertEqual(len(cur.customers),count)
        self.assertEqual(len(cur.contacts),(count+1)//2)
        for row in cur.contacts.values():
            self.assertEqual(cur.customers[row['customer_id']]['name'].split('-')[1],row['name'].split('-')[1])
        for item in result['items']:
            saved=item['result']['objects'];expected=item['preview']
            self.assertEqual(cur.customers[saved['customer']['id']]['name'],expected['customer']['customer_name'])
            if 'contact' in saved:self.assertEqual(cur.contacts[saved['contact']['id']]['customer_id'],saved['customer']['id'])
    def test_five_interleaved_no_contact_rows_then_explicit_expansion(self):self.run_flow(5,False)
    def test_twenty_rows_two_execution_pages_and_repeated_confirmation(self):self.run_flow(20,True)
