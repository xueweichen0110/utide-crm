"""Characterize legacy intake before extracting it; synthetic DB only."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from fastapi import HTTPException
from app import api
from app.access_control import Principal

class IntakeExtractionTests(unittest.TestCase):
    def run_intake(self, grant=True):
        principal=Principal('actor','sales-a','Sales A',frozenset({('crm','write_own')}) if grant else frozenset())
        request=SimpleNamespace(state=SimpleNamespace(principal=principal,request_id="synthetic"))
        db=MagicMock()
        conn=db.return_value.__enter__.return_value
        cur=conn.cursor.return_value.__enter__.return_value
        cur.fetchone.side_effect=[(11,),(22,)]
        data=api.SalesIntake(customer={'customer_name':'Synthetic'},activity={'raw_text':'User supplied meeting'})
        with patch.object(api,'get_connection',db),patch('app.leads.store.guard_customer_intake',return_value=None):
            result=api.create_sales_intake(data,request)
        return result,cur,conn

    def test_customer_activity_transaction_and_ownership(self):
        result,cur,conn=self.run_intake()
        self.assertEqual(result['customer'],{'id':11,'created':True})
        self.assertEqual(result['activity'],{'id':22,'created':True})
        self.assertIsNone(result['contact'])
        self.assertIsNone(result['opportunity'])
        inserts=[call.args for call in cur.execute.call_args_list if 'INSERT INTO customers' in call.args[0] or 'INSERT INTO sales_activities' in call.args[0]]
        self.assertEqual(len(inserts),2)
        self.assertEqual(inserts[0][1][-2:],('sales-a','Sales A'))
        self.assertIn('User supplied meeting',inserts[1][1])
        conn.commit.assert_called_once()

    def test_write_denial_precedes_database(self):
        with self.assertRaises(HTTPException) as error:self.run_intake(False)
        self.assertEqual(error.exception.status_code,403)



class ObjectWriterReuseTests(unittest.TestCase):
    def test_contact_can_write_against_existing_customer_without_customer_or_activity_write(self):
        from app.crm.contacts import write_contact
        cur=MagicMock();cur.fetchone.side_effect=[None,None,(31,)]
        data=api.SalesIntake(actor={'wecom_userid':'sales-a','display_name':'A'},customer={'customer_name':'Existing'},contact={'contact_name':'Buyer','email':'buyer@example.test'},activity={'raw_text':'unused'})
        self.assertEqual(write_contact(cur,data,11),(31,True))
        sql=' '.join(call.args[0] for call in cur.execute.call_args_list)
        self.assertIn('INSERT INTO contacts',sql)
        self.assertNotIn('INSERT INTO customers',sql)
        self.assertNotIn('sales_activities',sql)
        cur.connection.commit.assert_not_called()

    def test_absent_optional_objects_do_not_issue_sql(self):
        from app.crm.contacts import write_contact
        from app.crm.opportunities import write_opportunity
        cur=MagicMock()
        data=api.SalesIntake(customer={'customer_name':'Existing'},activity={'raw_text':'unused'})
        self.assertEqual(write_contact(cur,data,11),(None,False))
        self.assertEqual(write_opportunity(cur,data,11,None),(None,False))
        cur.execute.assert_not_called()

    def test_failure_never_commits_partial_combination(self):
        from app.crm.intake import execute_intake
        p=Principal('a','sales-a','A',frozenset({('crm','write_own')}))
        data=api.SalesIntake(customer={'customer_name':'Synthetic'},activity={'raw_text':'Meeting'})
        db=MagicMock();conn=db.return_value.__enter__.return_value
        with patch('app.crm.intake.write_customer',return_value=(11,True)),patch('app.crm.intake.write_contact',side_effect=RuntimeError('synthetic failure')):
            with self.assertRaises(HTTPException):execute_intake(data,p,'request',db)
        conn.commit.assert_not_called()
        self.assertIsNotNone(db.return_value.__exit__.call_args.args[0])

class CustomerStatusTests(unittest.TestCase):
    def test_new_customer_default_status_is_new_lead(self):
        from app.crm.models import CustomerInput
        self.assertEqual(CustomerInput(customer_name='Synthetic').status,'新线索')

    def test_status_is_inserted_but_existing_status_is_not_overwritten(self):
        from app.crm.customers import write_customer
        p=Principal('a','sales-a','A',frozenset({('crm','write_own')}))
        data=api.SalesIntake(actor={'wecom_userid':'sales-a','display_name':'A'},customer={'customer_name':'Synthetic'},activity={'raw_text':'Meeting'})
        cur=MagicMock();cur.fetchone.return_value=(11,)
        with patch('app.leads.store.guard_customer_intake',return_value=None):write_customer(cur,data,p)
        insert=next(c.args for c in cur.execute.call_args_list if 'INSERT INTO customers' in c.args[0])
        self.assertIn('status',insert[0]);self.assertIn('新线索',insert[1])
        cur.reset_mock();cur.fetchall.return_value=[(11,'sales-a')]
        with patch('app.leads.store.guard_customer_intake',return_value=11):self.assertEqual(write_customer(cur,data,p),(11,False))
        self.assertFalse(any('UPDATE customers' in c.args[0] for c in cur.execute.call_args_list))
