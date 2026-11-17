import unittest
from datetime import datetime,timezone
from unittest.mock import MagicMock,patch
from app.mail.crm_projection import ProjectionRepository


class EvidenceProjectionTests(unittest.TestCase):
    def test_only_unique_accepted_submission_projects_as_submitted(self):
        conn=MagicMock();conn.execute.return_value.fetchone.return_value=('reply@example.test',datetime(2026,11,16,tzinfo=timezone.utc))
        conn.execute.return_value.fetchall.return_value=[('accepted',)]
        row={'actor_userid':'a','mailbox':'own@example.test','message_id':'m@example.test',
             'direction':'outbound','sent_at':datetime.now(timezone.utc)}
        with patch('app.mail.crm_projection.get_connection') as connect:
            connect.return_value.__enter__.return_value=conn
            result=ProjectionRepository().enrich(row,{})
        self.assertEqual(result['delivery_status'],'已提交')
        self.assertEqual(result['reply_sender'],'reply@example.test')
        sql=' '.join(call.args[0] for call in conn.execute.call_args_list)
        self.assertIn("SET TRANSACTION READ ONLY",sql)
        self.assertIn("response_status IN ('human_reply','positive','negative')",sql)
        self.assertNotIn('UPDATE ',sql)

    def test_ambiguous_receipts_do_not_assert_delivery(self):
        conn=MagicMock();conn.execute.return_value.fetchone.return_value=None
        conn.execute.return_value.fetchall.return_value=[('accepted',),('accepted',)]
        row={'actor_userid':'a','mailbox':'own@example.test','message_id':'m@example.test',
             'direction':'outbound','sent_at':datetime.now(timezone.utc)}
        with patch('app.mail.crm_projection.get_connection') as connect:
            connect.return_value.__enter__.return_value=conn
            result=ProjectionRepository().enrich(row,{'delivery_status':'待确认'})
        self.assertEqual(result,{'delivery_status':'待确认'})
