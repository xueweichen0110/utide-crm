import unittest
from unittest.mock import MagicMock
from fastapi import HTTPException
from app.access_control import Principal
from app.crm.record_read import RecordRead, read_record

class RecordReads(unittest.TestCase):
 def setUp(self):
  self.p=Principal('a','sale','A',frozenset({('crm','read_own')}))
  self.conn=MagicMock()
  self.cur=self.conn.__enter__.return_value.cursor.return_value.__enter__.return_value
  self.request=RecordRead(kind='contact',id=2,customer_id=1)
 def read(self,row,parent='sale'):
  self.cur.fetchone.side_effect=[(parent,),(row,)]
  return read_record(self.p,self.request,connect=lambda:self.conn)
 def test_authorized_read_omits_internal_fields_and_marks_truncation(self):
  result=self.read({'id':2,'customer_id':1,'salesperson_userid':'sale','contact_name':'Ann','notes':'x'*6001,'sync_error':'secret','wecom_record_id':'remote'})
  self.assertNotIn('sync_error',result['record'])
  self.assertNotIn('wecom_record_id',result['record'])
  self.assertEqual(result['truncated_fields'],['notes'])
  self.assertEqual(len(result['record']['notes']),6000)
 def test_cross_customer_target_rejected(self):
  with self.assertRaises(HTTPException):
   self.read({'id':2,'customer_id':9,'salesperson_userid':'sale'})
 def test_foreign_parent_rejected_before_record_read(self):
  with self.assertRaises(HTTPException):self.read({},parent='other')
  self.assertEqual(self.cur.fetchone.call_count,1)
 def test_foreign_child_rejected(self):
  with self.assertRaises(HTTPException):
   self.read({'id':2,'customer_id':1,'salesperson_userid':'other'})
