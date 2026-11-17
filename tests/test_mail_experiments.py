import unittest
from datetime import datetime,timezone,timedelta
from app.mail.experiments import experiment_report


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        self.start=datetime(2026,11,1,tzinfo=timezone.utc)
        self.sent={'id':1,'actor_userid':'a','mailbox':'own','direction':'outbound','event_kind':'sent','message_id':'m','recipient_emails':['client'],'sent_at':self.start,'raw_data':{'mail_classification':'business'}}
        self.kw=dict(actor='a',mailbox='own',start=self.start,end=self.start+timedelta(days=1),as_of=self.start+timedelta(days=5))

    def test_reply_after_send_window_counts_and_other_actor_does_not(self):
        reply={**self.sent,'id':2,'message_id':'r','direction':'inbound','event_kind':'human_reply','received_at':self.start+timedelta(days=3),'refs':['m'],'sender_email':'client','response_status':'human_reply'}
        report=experiment_report([self.sent,reply,{**self.sent,'id':3,'actor_userid':'other'}],{1:{'source_id':'exhibition','batch_id':'batch1'}},**self.kw)
        self.assertEqual(report['cohorts'][0]['metrics']['confirmed_human_reply_rate'],1)
        self.assertFalse(report['cohorts'][0]['observation_complete'])

    def test_unassigned_is_not_guessed(self):
        report=experiment_report([self.sent],{},**self.kw)
        self.assertEqual(report['unassigned_mail_ids'],[1]);self.assertEqual(report['cohorts'],[])

    def test_missing_timezone_rejected(self):
        with self.assertRaises(ValueError):experiment_report([],{},**dict(self.kw,start=datetime(2026,11,1)))
