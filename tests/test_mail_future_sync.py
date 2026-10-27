"""Future-only initialization never searches or reads old message bodies."""
from unittest.mock import MagicMock,patch
from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import datetime,timezone
import unittest
from app.mail import sync,sync_control


class FutureSyncTests(unittest.TestCase):
    def test_reply_evidence_is_scoped_to_own_mailbox_without_crm(self):
        from app.mail.store import MailStore
        p=MagicMock();p.userid='a'
        with patch('app.mail.store.get_connection') as get:
            cur=get.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
            cur.fetchall.return_value=[{'id':9,'event_kind':'auto_reply'}]
            rows=MailStore().linked_replies(p,'a@example.test','sent-id@example.test')
            self.assertEqual(rows,[{'id':9,'event_kind':'auto_reply'}])
            self.assertEqual(cur.execute.call_args.args[1],('a','a@example.test','sent-id@example.test'))
            self.assertIn('refs ? %s',cur.execute.call_args.args[0])
            self.assertNotIn('UPDATE',cur.execute.call_args.args[0])

    def test_read_sent_mail_reports_only_real_reply_evidence(self):
        from app.mail.pilot import PilotService
        p=MagicMock();store=MagicMock();store.message.return_value={'direction':'sent','message_id':'real-id'}
        store.linked_replies.return_value=[]
        service=PilotService(store=store)
        with patch.object(service,'authorize',return_value='a@example.test'):
            result=service.handle(p,{'action':'read','message_id':1})
        self.assertEqual(result['data']['reply_evidence']['state'],'no_linked_mail_recorded')
        store.linked_replies.assert_called_once_with(p,'a@example.test','real-id')

    def test_signature_is_optional_and_does_not_add_a_placeholder(self):
        from app.mail.pilot import PilotService,signature
        with patch('app.mail.setup.signature_pair',return_value=None):
            self.assertEqual(signature('a'),'')
        p=MagicMock();p.userid='a';service=PilotService(store=MagicMock(),signature_loader=lambda user:'')
        with patch.object(service,'validate_target',return_value={'kind':'mailbox_draft'}):
            result=service.prepare_action(p,'a@example.test',{'subject':'Meeting','body':'Hello,\n\nNep','to':''})
        self.assertEqual(result['payload']['body'],'Hello,\n\nNep')

    def test_sync_does_not_automatically_match_crm_or_refresh_business_state(self):
        principal=MagicMock();principal.userid='a';store=MagicMock();box=MagicMock()
        with patch.object(sync,'pilot_users',return_value=['a']),patch.object(sync,'require_ready'), \
             patch.object(sync,'authorize_mail',return_value='a@example.test'), \
             patch.object(sync,'account_configs',return_value={'a':{}}), \
             patch.object(sync,'get_connection') as get, \
             patch.object(sync,'fetch_batch',return_value=([],1,0,True,False)), \
             patch.object(sync,'persist_batch'), \
             patch.object(sync,'reconcile_threads') as reconcile,patch.object(sync,'refresh_lead_states') as refresh:
            cur=get.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
            cur.fetchone.return_value=(True,)
            cur.fetchall.return_value=[{'folder':'INBOX','backfill':False}]
            result=sync.sync_user('a',connector=lambda actor:(box,'Drafts'),principal_loader=lambda actor:principal,store=store)
            self.assertEqual(result['status'],'ok')
            reconcile.assert_not_called();refresh.assert_not_called()
            store.match.assert_not_called();store.match_thread.assert_not_called()

    def test_incremental_pass_reads_only_uid_after_initial_baseline(self):
        box=MagicMock();box.select.return_value=('OK',[])
        box.response.return_value=('UIDVALIDITY',[b'22'])
        def uid(command,*args):
            if command=='SEARCH': return 'OK',[b'499 500 501']
            if args[-1]=='(RFC822.SIZE INTERNALDATE)':
                return 'OK',[b'501 (RFC822.SIZE 100 INTERNALDATE "22-Oct-2026 12:00:00 +0000")']
            return 'OK',[(b'501',b'From: sender@example.test\r\nTo: recipient@example.test\r\n\r\nNew mail')]
        box.uid.side_effect=uid
        rows,_,last,_,_=sync.fetch_batch(box,'INBOX',dict(uidvalidity=22,last_uid=500,since_date=None,backfill=False))
        self.assertEqual([row['uid'] for row in rows],[501])
        self.assertEqual(last,501)
        self.assertEqual(box.uid.call_args_list[0].args,('SEARCH',None,'UID','501:*'))

    def test_chat_sync_command_cannot_queue_history(self):
        from app.mail.pilot import PilotService
        p=MagicMock();store=MagicMock();service=PilotService(store=store)
        with patch.object(service,'authorize',return_value='a@example.test'):
            result=service.handle(p,{'action':'sync','days':90})
        store.request_sync.assert_not_called()
        self.assertIn('未导入历史',result['message'])

    def test_rollout_gate_is_closed_until_explicitly_initialized(self):
        with TemporaryDirectory() as folder,patch.object(sync_control,'READY',Path(folder)/'ready'):
            with self.assertRaises(ValueError): sync_control.require_ready()
            sync_control.READY.write_text('future-v1',encoding='ascii')
            sync_control.require_ready()

    def test_first_connection_anchors_at_uidnext_without_reading_history(self):
        box=MagicMock();box.select.return_value=('OK',[])
        box.response.side_effect=lambda key:(key,[b'22' if key=='UIDVALIDITY' else b'501'])
        rows,validity,last,complete,reset=sync.fetch_batch(box,'INBOX',dict(uidvalidity=None,last_uid=0,since_date=None,backfill=False))
        self.assertEqual((rows,validity,last,complete),([],22,500,True))
        box.uid.assert_not_called()

    def test_uidvalidity_reset_does_not_trigger_implicit_history_import(self):
        box=MagicMock();box.select.return_value=('OK',[])
        box.response.side_effect=lambda key:(key,[b'23' if key=='UIDVALIDITY' else b'700'])
        with self.assertRaises(sync.UIDValidityChanged):
            sync.fetch_batch(box,'INBOX',dict(uidvalidity=22,last_uid=500,since_date=None,backfill=False))
        box.uid.assert_not_called()

    def test_missing_uidnext_fails_without_advancing_anything(self):
        box=MagicMock();box.select.return_value=('OK',[])
        box.response.side_effect=lambda key:(key,[b'22'] if key=='UIDVALIDITY' else [])
        with self.assertRaises(ValueError):
            sync.fetch_batch(box,'INBOX',dict(uidvalidity=None,last_uid=0,since_date=None,backfill=False))
        box.uid.assert_not_called()


if __name__=='__main__': unittest.main()
