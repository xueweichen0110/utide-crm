"""Mailbox-only drafts: no CRM identity, no recipient yet, explicit review and confirmation."""
import unittest
from unittest.mock import patch,MagicMock
from app.access_control import Principal
from app.mail.pilot import PilotService
from tests.test_mail_pilot import FakeStore,FakeMailbox,CONFIG

class StandaloneTests(unittest.TestCase):
    def test_company_labels_blank_recipient_and_old_signature_is_ignored(self):
        result=self.service.handle(self.p,dict(action='draft',company_name='Example Bio',subject='Introduction',body='Hello'))
        self.assertIn('Example Bio',result['message'])
        self.assertNotIn('Signed A',result['message'])
        self.assertEqual(self.service.confirm(self.p,result['confirmation_token'])['state'],'draft_created')
        from email import message_from_bytes
        msg=message_from_bytes(self.box.appended[0])
        self.assertIsNone(msg['To'])
        self.assertNotIn('Signed A',msg.get_payload(decode=True).decode())

    def setUp(self):
        self.env=patch.dict('os.environ',{'UTIDE_MAIL_ACCOUNTS_JSON':CONFIG,'UTIDE_MAIL_PILOT_USERS':'pilot-a,pilot-b'})
        self.env.start();self.addCleanup(self.env.stop)
        self.p=Principal('pilot-a',None,'Admin A',frozenset({('mail:a@example.test','read_own'),('mail:a@example.test','write_own')}))
        self.store=FakeStore();self.box=FakeMailbox()
        self.store.target_snapshot=MagicMock(side_effect=AssertionError('CRM must not be queried'))
        self.service=PilotService(self.store,lambda uid:self.p,lambda uid:(self.box,'Drafts'),lambda uid:'Signed A')

    def test_mailbox_only_draft_needs_no_crm_or_registered_contact(self):
        result=self.service.handle(self.p,dict(action='draft',to='meeting@example.test',subject='Meeting notes',body='Summary'))
        self.assertIn('meeting@example.test',result['message'])
        self.assertEqual(self.box.appended,[])
        self.assertEqual(self.service.confirm(self.p,result['confirmation_token'])['state'],'draft_created')
        self.assertEqual(len(self.box.appended),1)
        self.store.target_snapshot.assert_not_called()

    def test_missing_recipient_can_be_reviewed_saved_and_filled_later(self):
        result=self.service.handle(self.p,dict(action='draft',subject='Meeting notes',body='Summary'))
        self.assertIn('待补充',result['message'])
        self.assertEqual(self.box.appended,[])
        self.service.confirm(self.p,result['confirmation_token'])
        from email import message_from_bytes
        self.assertIsNone(message_from_bytes(self.box.appended[0]).get('To'))
        self.box.source=self.box.appended[0]
        edited=self.service.handle(self.p,dict(action='draft',edit_id=result['draft_id'],to='meeting@example.test',subject='Meeting notes',body='Summary'))
        self.assertEqual(self.service.confirm(self.p,edited['confirmation_token'])['state'],'draft_created')
        self.assertIn(b'meeting@example.test',self.box.appended[-1])

    def test_partial_crm_target_does_not_fall_back_to_standalone(self):
        for extra in ({'target_kind':'customer'},{'target_id':1}):
            with self.assertRaises(ValueError): self.service.handle(self.p,dict(action='draft',subject='S',body='B',**extra))

    def test_invalid_nonempty_recipient_and_hidden_headers_are_rejected(self):
        for recipient in ['bad','a@example.test,b@example.test','group:a@example.test','a@example.test\r\nBcc: other@example.test']:
            with self.assertRaises(ValueError): self.service.handle(self.p,dict(action='draft',to=recipient,subject='S',body='B'))

    def test_standalone_reply_uses_real_own_mail_without_a_crm_link(self):
        self.store.message=MagicMock(return_value={'direction':'received','sender':'meeting@example.test','message_id':'real@example.test','refs':[]})
        result=self.service.handle(self.p,dict(action='draft',reply_id=7,subject='Re: meeting',body='Thank you'))
        self.assertIn('meeting@example.test',result['message'])
        self.service.confirm(self.p,result['confirmation_token'])
        self.assertIn(b'In-Reply-To: <real@example.test>',self.box.appended[0])
        with self.assertRaises(ValueError):
            self.service.handle(self.p,dict(action='draft',reply_id=7,to='other@example.test',subject='Re:',body='B'))

    def test_standalone_proposal_does_not_resolve_any_crm_canonical_target(self):
        from app.mail.store import MailStore
        from datetime import datetime,timezone,timedelta
        cursor=MagicMock();cursor.fetchone.side_effect=[None,{'id':'new'}];cursor.fetchall.return_value=[]
        row=dict(id='new',actor_userid='pilot-a',mailbox='a@example.test',dedupe_hash='hash',token_hash='token',target_hash='standalone',payload={'to':'','subject':'S','body':'B'},expires_at=datetime.now(timezone.utc)+timedelta(minutes=10))
        with patch('app.mail.store.get_connection') as conn,patch('app.mail.store.canonical',side_effect=AssertionError('CRM must not be queried')):
            conn.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value=cursor
            self.assertTrue(MailStore().propose(row)[1])

    def test_real_reply_deduplication_does_not_depend_on_crm_mode(self):
        from app.mail.store import MailStore
        for new_linked in (False,True):
            payload={'to':'meeting@example.test','subject':'Re:','body':'B','reply_id':7}
            other=dict(payload)
            (payload if new_linked else other).update(target_kind='customer',target_id=1)
            from datetime import datetime,timezone,timedelta
            row=dict(id='new',actor_userid='pilot-a',mailbox='a@example.test',dedupe_hash='new',payload=payload,token_hash='token',target_hash='target',expires_at=datetime.now(timezone.utc)+timedelta(minutes=10))
            cursor=MagicMock();cursor.fetchone.side_effect=[None,{'id':'new'}]
            cursor.fetchall.return_value=[{'id':'old','state':'pending','actor_userid':'pilot-a','payload':other}]
            with patch('app.mail.store.get_connection') as conn,patch('app.mail.store.canonical',return_value=('customer',1)):
                conn.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value=cursor
                with self.assertRaisesRegex(ValueError,'已有'): MailStore().propose(row)

    def test_own_mail_read_and_list_do_not_require_crm_even_when_a_message_has_old_links(self):
        from app.mail.store import MailStore
        store=MailStore();cursor=MagicMock()
        message={'id':1,'customer_id':7,'subject':'Meeting'}
        cursor.fetchone.return_value=message;cursor.fetchall.return_value=[message]
        with patch('app.mail.store.get_connection') as conn,patch.object(store,'message_visible',side_effect=AssertionError('mailbox permission is independent')):
            conn.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value=cursor
            self.assertEqual(store.message(self.p,'a@example.test',1),message)
            self.assertEqual(store.list_messages(self.p,'a@example.test'),[message])
        for call in cursor.execute.call_args_list:
            self.assertIn('actor_userid=%s',call.args[0])
            self.assertIn('mailbox=%s',call.args[0])

    def test_mailbox_permission_revocation_still_blocks_standalone_confirmation(self):
        result=self.service.handle(self.p,dict(action='draft',subject='S',body='B'))
        self.p=Principal('pilot-a',None,'Admin',frozenset())
        from fastapi import HTTPException
        with self.assertRaises(HTTPException): self.service.confirm(self.p,result['confirmation_token'])
        self.assertEqual(self.box.appended,[])

if __name__=='__main__': unittest.main()
