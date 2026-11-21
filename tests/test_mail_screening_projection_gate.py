import os
import unittest
from unittest.mock import patch, MagicMock
from app.mail import webhook_sync


class GateTests(unittest.TestCase):
    def test_nonbusiness_mail_has_no_projection_or_write(self):
        conn=MagicMock()
        cfg=('https://example.test/webhook','target',{}, {}, {})
        with patch.object(webhook_sync,'load',return_value={'id':3}), \
                patch('app.mail.followup_scope.in_followup_scope',return_value=True), \
                patch('app.mail.business_screening.projection_gate',return_value=False), \
                patch.object(webhook_sync,'payload',side_effect=AssertionError('must not render')), \
                patch.object(webhook_sync,'send_add_record',side_effect=AssertionError('must not write')):
            result=webhook_sync.process(conn,MagicMock(),'mail',3,'sales','sales@example.test',cfg,True)
        self.assertEqual(result['state'],'not_projected_screening')

    def test_incomplete_mail_fails_closed_without_database_reads(self):
        from app.mail.business_screening import projection_gate
        cur=MagicMock()
        with patch.dict(os.environ,{},clear=True):
            self.assertFalse(projection_gate(cur,{'id':1},'sales','sales@example.test'))
        cur.execute.assert_not_called()

    def test_rules_admit_external_inquiries_without_references(self):
        from app.mail.business_screening import projection_gate

        mailbox = 'sales@example.test'
        sent = {'actor_userid': 'sales', 'mailbox': mailbox, 'direction': 'outbound',
                'event_kind': 'sent', 'sent_at': '2026-11-01',
                'recipient_emails': ['buyer@customer.test']}
        reply = {'actor_userid': 'sales', 'mailbox': mailbox, 'direction': 'inbound',
                 'event_kind': 'reply_unreviewed', 'received_at': '2026-11-02',
                 'refs': ['sent-id'], 'sender_email': 'buyer@customer.test'}
        cur = MagicMock()
        cur.fetchall.return_value = [sent]
        with patch.dict(os.environ, {}, clear=True), \
                patch('app.mail.business_screening.interpret', side_effect=AssertionError('model called')):
            self.assertTrue(projection_gate(cur, sent, 'sales', mailbox))
            self.assertTrue(projection_gate(cur, reply, 'sales', mailbox))
            self.assertTrue(projection_gate(cur, {**reply, 'refs': []}, 'sales', mailbox))
            self.assertFalse(projection_gate(cur, {**reply, 'sender_email': 'other@example.test'}, 'sales', mailbox))
            self.assertFalse(projection_gate(cur, {**reply, 'event_kind': 'auto_reply'}, 'sales', mailbox))
        cur.execute.assert_not_called()

    def test_reply_worker_does_not_call_model_without_screening(self):
        from scripts.reply_analysis_worker import run
        model=MagicMock(side_effect=AssertionError('must not call model'))
        with patch.dict(os.environ,{'UTIDE_MAIL_REPLY_ANALYSIS_ENABLED':'1'},clear=True):
            self.assertEqual(run('sales',model=model),{'state':'disabled'})
        model.assert_not_called()
