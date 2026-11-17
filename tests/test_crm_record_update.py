import unittest
from unittest.mock import Mock
from fastapi import HTTPException
from app.access_control import Principal
from app.crm.record_update import RecordUpdate,snapshot_record,apply_record
from app.crm.operations import IntakePayload

class RecordUpdates(unittest.TestCase):
 def setUp(self):
  self.p=Principal('a','sale','A',frozenset({('crm','write_own')}))
  self.row={'id':2,'customer_id':1,'salesperson_userid':'sale','contact_name':'Old','notes':'existing','wecom_record_id':'remote'}
  self.cur=Mock();self.cur.fetchone.side_effect=[('sale',),(self.row,)]
 def test_same_record_update_and_notes(self):
  payload=IntakePayload(customer_id=1,record_update={'kind':'contact','id':2,'fields':{'phone':'123'},'append_notes':'extra'})
  result=apply_record(self.cur,self.p,payload)
  self.assertEqual(result,{'contact':{'id':2,'created':False}})
  sql,args=self.cur.execute.call_args.args
  self.assertTrue(sql.startswith('UPDATE contacts SET '))
  self.assertNotIn('wecom_record_id=',sql)
  self.assertEqual(args[-1],2)
 def test_cross_customer_rejected(self):
  with self.assertRaisesRegex(ValueError,'不属于'):
   snapshot_record(self.cur,self.p,9,RecordUpdate(kind='contact',id=2,fields={'phone':'123'}),{})
 def test_owner_and_foreign_key_are_not_business_fields(self):
  for field in ('customer_id','salesperson_userid','wecom_record_id'):
   with self.assertRaises(ValueError):
    RecordUpdate(kind='contact',id=2,fields={field:'2'})
 def test_no_notes_on_opportunity(self):
  with self.assertRaisesRegex(ValueError,'没有备注'):
   RecordUpdate(kind='opportunity',id=2,append_notes='x')
 def test_unprivileged_owner_rejected(self):
  self.cur.fetchone.side_effect=[('other',)]
  with self.assertRaises(HTTPException):
   snapshot_record(self.cur,self.p,1,RecordUpdate(kind='contact',id=2,fields={'phone':'123'}),{})

class TypedRecordFields(unittest.TestCase):
 def test_quantity_and_dates_preserve_zero(self):
  value=RecordUpdate(kind='customer',id=1,fields={'expected_purchase_qty_g':0,'next_followup_date':'2026-11-03'})
  self.assertEqual(value.fields['expected_purchase_qty_g'],'0')
 def test_null_preserves_stored_value(self):
  value=RecordUpdate(kind='customer',id=1,fields={'next_followup_date':None},append_notes='说明')
  self.assertEqual(value.fields,{})
 def test_invalid_values_rejected(self):
  for value in (True,-1,'NaN','100000000000', '1.0001'):
   with self.subTest(value=value),self.assertRaises(ValueError):
    RecordUpdate(kind='opportunity',id=1,fields={'expected_quantity_g':value})
  with self.assertRaises(ValueError):
   RecordUpdate(kind='customer',id=1,fields={'next_followup_date':'2026-02-30'})
 def test_system_fields_rejected(self):
  with self.assertRaises(ValueError):
   RecordUpdate(kind='customer',id=1,fields={'salesperson_userid':'other'})
