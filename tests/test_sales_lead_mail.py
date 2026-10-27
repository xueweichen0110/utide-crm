import unittest
from unittest.mock import Mock,MagicMock,patch
from fastapi import HTTPException
from app.access_control import Principal
from app.mail.pilot import PilotService,MailAction
from app.mail.store import MailStore


class BusinessLeadMailTests(unittest.TestCase):
    def setUp(self):
        self.p=Principal('a','crm-a','A',frozenset())

    def test_business_lead_is_distinct_from_legacy_lead_in_schema(self):
        self.assertEqual(MailAction(action='draft',target_kind='business_lead',target_id=1).target_kind,'business_lead')

    def test_business_link_is_checked_before_returning_mail(self):
        store=MailStore()
        with patch.object(store,'target_snapshot',side_effect=HTTPException(404,'hidden')) as target:
            self.assertFalse(store.message_visible(self.p,{'business_lead_id':8,'lead_id':None,'customer_id':None}))
            target.assert_called_once_with(self.p,'business_lead',8)

    def test_unchanged_business_target_can_reply_but_converted_target_requires_new_preview(self):
        store=Mock()
        store.target_snapshot.return_value=dict(blocked=False,contacted=True,addresses=['buyer@alpha.test'],converted=False)
        store.message.return_value=dict(direction='received',business_lead_id=7,lead_id=None,customer_id=None,
                                        sender='buyer@alpha.test',message_id='incoming',refs=[])
        service=PilotService(store)
        service.authorize=Mock(return_value='a@alpha.test')
        payload=dict(target_kind='business_lead',target_id=7,to='buyer@alpha.test',reply_id=9)
        service.validate_target(self.p,payload)
        self.assertEqual(payload['in_reply_to'],'incoming')
        store.target_snapshot.return_value['converted']=True
        with self.assertRaises(ValueError): service.validate_target(self.p,payload)

    def test_thread_aliases_resolve_once_and_do_not_mix_unrelated_targets(self):
        conn=MagicMock()
        cur=conn.cursor.return_value.__enter__.return_value
        cur.fetchall.return_value=[dict(lead_id=1),dict(business_lead_id=1)]
        store=MailStore()
        with patch.object(store,'message_visible',return_value=True),patch('app.mail.store.canonical',return_value=('customer',20)):
            self.assertEqual(store.match_thread(conn,self.p,'a@alpha.test',['mid']),('customer',20))
        with patch.object(store,'message_visible',return_value=True),patch('app.mail.store.canonical',side_effect=lambda c,k,i:(k,i)):
            self.assertEqual(store.match_thread(conn,self.p,'a@alpha.test',['mid']),(None,None))

    def test_customer_snapshot_counts_mail_sent_before_conversion(self):
        conn=MagicMock()
        conn.__enter__.return_value=conn
        cur=conn.cursor.return_value.__enter__.return_value
        def execute(sql,args=None):
            if 'SELECT * FROM customers' in sql:
                cur.fetchone.return_value=dict(customer_name='Alpha',salesperson_userid='crm-a',status=None)
            elif 'customer_email_interactions' in sql:
                cur.fetchone.return_value={'exists':1}
            else:cur.fetchone.return_value=None
        cur.execute.side_effect=execute
        cur.fetchall.return_value=[{'email':'buyer@alpha.test'}]
        p=Principal('a','crm-a','A',frozenset({('crm','read_own')}))
        with patch('app.mail.store.get_connection',return_value=conn):
            snapshot=MailStore().target_snapshot(p,'customer',20)
        self.assertTrue(snapshot['contacted'])


if __name__=='__main__':unittest.main()
