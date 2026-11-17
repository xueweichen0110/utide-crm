"""Independent CRM operations use shared writers, without network or database."""
import unittest
from unittest.mock import MagicMock, patch
from app.access_control import Principal

class IndependentIntakeTests(unittest.TestCase):
    def test_customer_only_does_not_create_activity(self):
        from app.crm.operations import IntakePayload, apply_objects
        p=Principal('a','sales-a','A',frozenset({('crm','write_own')}))
        cur=MagicMock()
        payload=IntakePayload(customer={'customer_name':'Synthetic'})
        with patch('app.crm.operations.write_customer',return_value=(11,True)),patch('app.crm.operations.write_activity') as activity,patch('app.crm.operations.write_contact') as contact,patch('app.crm.operations.write_opportunity') as opportunity:
            result=apply_objects(cur,p,payload)
        self.assertEqual(result['customer']['id'],11)
        for writer in (activity,contact,opportunity):writer.assert_not_called()

    def test_contact_requires_customer_reference(self):
        from app.crm.operations import IntakePayload
        with self.assertRaises(ValueError):IntakePayload(contact={'contact_name':'Buyer'})

    def test_unknown_fields_and_identity_are_not_ignored(self):
        from app.crm.operations import IntakePayload
        for data in [{'customer':{'customer_name':'A','owner':'b'}},{'customer':{'customer_name':'A'},'table':'other'}]:
            with self.assertRaises(ValueError):IntakePayload.model_validate(data)

class ConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.p=Principal('a','sales-a','A',frozenset({('crm','write_own')}))
        self.db=MagicMock()
        self.cur=self.db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value

    def test_repeated_confirmation_returns_saved_result_without_writers(self):
        from app.crm.operations import IntakeService
        result={'status':'pg_saved','objects':{'customer':{'id':11}}}
        self.cur.fetchone.return_value=('sales-a',{},'version',None,result)
        service=IntakeService(self.db,lambda uid:self.p)
        with patch('app.crm.operations.apply_objects') as write:
            self.assertEqual(service.confirm(self.p,'ci.synthetic','request'),result)
            write.assert_not_called()

    def test_revocation_rejects_before_reading_preview(self):
        from app.crm.operations import IntakeService
        from fastapi import HTTPException
        service=IntakeService(self.db,lambda uid:Principal(uid,'sales-a','A',frozenset()))
        with self.assertRaises(HTTPException):service.confirm(self.p,'ci.synthetic','request')
        self.db.assert_not_called()

    def test_changed_snapshot_never_writes(self):
        from app.crm.operations import IntakeService
        from datetime import datetime,timedelta,timezone
        self.cur.fetchone.return_value=('sales-a',{'customer_id':11,'contact':{'contact_name':'Buyer'}},'old',datetime.now(timezone.utc)+timedelta(minutes=5),None)
        service=IntakeService(self.db,lambda uid:self.p)
        with patch('app.crm.operations.snapshot',return_value='new'),patch('app.crm.operations.apply_objects') as write:
            with self.assertRaises(ValueError):service.confirm(self.p,'ci.synthetic','request')
            write.assert_not_called()

class RelatedObjectTests(unittest.TestCase):
    def test_existing_customer_cross_owner_is_rejected(self):
        from app.crm.operations import IntakePayload,snapshot
        from fastapi import HTTPException
        p=Principal('a','sales-a','A',frozenset({('crm','write_own')}))
        cur=MagicMock();cur.fetchone.return_value=('sales-b',{'id':11})
        with self.assertRaises(HTTPException):snapshot(cur,p,IntakePayload(customer_id=11,activity={'raw_text':'Meeting'}))
        self.assertEqual(cur.execute.call_count,1)

    def test_activity_only_never_calls_other_writers(self):
        from app.crm.operations import IntakePayload,apply_objects
        p=Principal('a','sales-a','A',frozenset({('crm','write_own')}))
        with patch('app.crm.operations.write_customer') as customer,patch('app.crm.operations.write_contact') as contact,patch('app.crm.operations.write_opportunity') as opportunity,patch('app.crm.operations.write_activity',return_value=41):
            result=apply_objects(MagicMock(),p,IntakePayload(customer_id=11,activity={'raw_text':'Meeting'}))
            self.assertEqual(result,{'activity':{'id':41,'created':True}})
            for writer in (customer,contact,opportunity):writer.assert_not_called()

class WriterSelectionTests(unittest.TestCase):
    def test_contact_and_opportunity_independent_dispatch(self):
        from app.crm.operations import IntakePayload,apply_objects
        p=Principal('a','sales-a','A',frozenset({('crm','write_own')}))
        for field,fields,writer in [('contact',{'contact_name':'Buyer'},'write_contact'),('opportunity',{'should_create_or_update':True,'product_name':'Product'},'write_opportunity')]:
            with self.subTest(field=field),patch('app.crm.operations.write_customer') as customer,patch('app.crm.operations.write_activity') as activity,patch('app.crm.operations.'+writer,return_value=(21,True)):
                result=apply_objects(MagicMock(),p,IntakePayload.model_validate({'customer_id':11,field:fields}))
                self.assertEqual(result,{field:{'id':21,'created':True}})
                customer.assert_not_called();activity.assert_not_called()
