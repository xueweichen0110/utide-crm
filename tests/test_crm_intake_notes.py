import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from app.crm.models import ActorInput
from app.crm.operations import IntakePayload


class IntakeNotesTests(unittest.TestCase):
    def test_contact_public_channels_survive_insert(self):
        from app.crm.contacts import write_contact
        fields={'contact_name':'Buyer','whatsapp':'+1 555 0100','linkedin_url':'https://www.linkedin.com/in/test-fixture/','preferred_contact_channel':'邮件','status':'待联系'}
        payload=IntakePayload(customer_id=11,contact=fields)
        cur=MagicMock();cur.fetchone.side_effect=[None,(12,)]
        write_contact(cur,SimpleNamespace(contact=payload.contact,actor=ActorInput(wecom_userid='test')),11)
        sql,values=cur.execute.call_args_list[1].args
        for key,value in fields.items():self.assertIn(key,sql);self.assertIn(value,values)
        self.assertEqual(sql.count('%s'),len(values))
    def test_customer_purchase_fields_are_written_without_losing_precision(self):
        from app.crm.customers import write_customer
        payload=IntakePayload(customer={'customer_name':'Test','expected_purchase_qty_g':'123.456','purchase_frequency':'季度'})
        cur=MagicMock();cur.fetchone.return_value=(11,)
        data=SimpleNamespace(customer=payload.customer,contact=None,actor=ActorInput(wecom_userid='test'))
        with patch('app.leads.store.guard_customer_creation',return_value=None):write_customer(cur,data,MagicMock())
        sql,values=cur.execute.call_args_list[0].args
        self.assertIn('expected_purchase_qty_g',sql);self.assertIn('purchase_frequency',sql)
        from decimal import Decimal
        self.assertIn(Decimal('123.456'),values);self.assertIn('季度',values)
        self.assertEqual(sql.count('%s'),len(values))

    def test_invalid_purchase_quantity_is_rejected_before_preview(self):
        for value in ('-1','1.2345','100000000000','NaN',True):
            with self.subTest(value=value),self.assertRaises(ValueError):
                IntakePayload(customer={'customer_name':'Test','expected_purchase_qty_g':value})
    def test_customer_state_survives_creation(self):
        from app.crm.customers import write_customer
        payload=IntakePayload(customer={'customer_name':'Test','state':'Ontario','city':'Toronto'})
        cur=MagicMock();cur.fetchone.return_value=(11,)
        data=SimpleNamespace(customer=payload.customer,contact=None,actor=ActorInput(wecom_userid='test'))
        with patch('app.leads.store.guard_customer_creation',return_value=None):write_customer(cur,data,MagicMock())
        sql,values=cur.execute.call_args_list[0].args
        self.assertIn('state',sql);self.assertIn('Ontario',values)
        self.assertIn('city',sql);self.assertIn('Toronto',values)
        self.assertEqual(sql.count('%s'),len(values))
    def test_customer_notes_survive_preview_and_insert(self):
        from app.crm.customers import write_customer
        payload = IntakePayload(customer={'customer_name': 'Test', 'notes': '补充资料'})
        self.assertEqual(payload.model_dump()['customer']['notes'], '补充资料')
        cur = MagicMock()
        cur.fetchone.return_value = (11,)
        data = SimpleNamespace(customer=payload.customer, contact=None,
                               actor=ActorInput(wecom_userid='test'))
        with patch('app.leads.store.guard_customer_creation', return_value=None):
            write_customer(cur, data, MagicMock())
        sql, values = cur.execute.call_args_list[0].args
        self.assertIn('notes', sql)
        self.assertIn('补充资料', values)
        self.assertEqual(sql.count('%s'), len(values))

    def test_contact_notes_survive_preview_and_insert(self):
        from app.crm.contacts import write_contact
        payload = IntakePayload(customer_id=11, contact={'contact_name': 'Test', 'notes': '偏好电话联系'})
        self.assertEqual(payload.model_dump()['contact']['notes'], '偏好电话联系')
        cur = MagicMock()
        cur.fetchone.side_effect = [None, (12,)]
        data = SimpleNamespace(contact=payload.contact, actor=ActorInput(wecom_userid='test'))
        write_contact(cur, data, 11)
        sql, values = cur.execute.call_args_list[1].args
        self.assertIn('notes', sql)
        self.assertIn('偏好电话联系', values)
        self.assertEqual(sql.count('%s'), len(values))
