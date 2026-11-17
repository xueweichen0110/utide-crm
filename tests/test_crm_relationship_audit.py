import unittest
from scripts.audit_crm_relationships import compare_batch_item

class RelationshipAuditTests(unittest.TestCase):
    def setUp(self):
        self.item={'row':3,'preview':{'customer':{'customer_name':'C'},'contact':{'contact_name':'Contact C'}},'result':{'status':'pg_saved','objects':{'customer':{'id':90},'contact':{'id':7},'opportunity':{'id':501},'activity':{'id':1001}}}}
        self.records={'customer':{'id':90,'customer_name':'C'},'contact':{'id':7,'customer_id':90,'contact_name':'Contact C'},'opportunity':{'id':501,'customer_id':90},'activity':{'id':1001,'customer_id':90}}
    def test_nonconsecutive_ids_and_skipped_rows_remain_consistent(self):
        self.assertEqual(compare_batch_item(self.item,self.records)['state'],'consistent')
    def test_valid_foreign_key_pointing_at_other_customer_is_detected(self):
        self.records['contact']['customer_id']=3
        result=compare_batch_item(self.item,self.records)
        self.assertIn('contact_wrong_customer',result['issues'])
    def test_deleted_records_are_unknown_not_claimed_consistent(self):
        del self.records['contact']
        self.assertEqual(compare_batch_item(self.item,self.records)['state'],'cannot_verify_missing_records')
    def test_name_mismatch_is_not_confused_with_foreign_key_integrity(self):
        self.records['contact']['contact_name']='Contact A'
        self.assertIn('contact_name_changed_or_mismatch',compare_batch_item(self.item,self.records)['issues'])
    def test_unconfirmed_row_is_not_claimed_written(self):
        self.item['result']=None
        self.assertEqual(compare_batch_item(self.item,{})['state'],'not_saved_or_outcome_unknown')
