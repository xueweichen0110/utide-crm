import unittest
from unittest.mock import Mock
from app.crm.activities import write_activity

class RelationshipWriteGuardTests(unittest.TestCase):
    def test_activity_cannot_reference_another_customers_contact(self):
        cur=Mock();cur.fetchone.return_value=(106,)
        with self.assertRaisesRegex(ValueError,'不属于本客户'):
            write_activity(cur,Mock(),78,55,None)
        self.assertFalse(any('INSERT INTO sales_activities' in call.args[0] for call in cur.execute.call_args_list))

class ProjectionRelationshipTests(unittest.TestCase):
    def test_sync_rejects_valid_record_ids_from_wrong_customer(self):
        from app import sync_engine as sync
        row={'id':190,'customer_id':78,'contact_id':55,'contact_customer_id':106,'customer_wecom_record_id':'customer-78','contact_wecom_record_id':'contact-55'}
        with self.assertRaisesRegex(RuntimeError,'关联联系人'):
            sync._validate_sales_activity(row)
