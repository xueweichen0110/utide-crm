import unittest
from datetime import datetime,timezone

class EngagementTests(unittest.TestCase):
    def setUp(self):
        self.sent={'id':1,'actor_userid':'a','mailbox':'own@example.test','direction':'outbound','event_kind':'sent',
            'logical_key':'one','message_id':'A@example.test','recipient_emails':['client@example.test'],
            'business_lead_id':1,'refs':[],'raw_data':{},'sent_at':datetime.now(timezone.utc)}
    def reply(self,kind='reply_unreviewed',key='reply'):
        return {**self.sent,'direction':'inbound','event_kind':kind,'logical_key':key,'message_id':key,
            'sender_email':'client@example.test','refs':['A@example.test'],'response_status':'pending'}
    def test_duplicates_auto_replies_and_security_do_not_inflate_reply_rate(self):
        from app.mail.engagement import summarize
        rows=[self.sent,dict(self.sent,id=2),self.reply('auto_reply'),self.reply(),self.reply(),
            {**self.reply(),'raw_data':{'mail_classification':'security_notice'}}]
        result=summarize(rows)
        self.assertEqual(result['sent_messages'],1);self.assertEqual(result['non_auto_replied_contacts'],1)
        self.assertEqual(result['non_auto_reply_rate'],1);self.assertEqual(result['confirmed_human_reply_rate'],0)
    def test_unrelated_mail_does_not_count_as_reply(self):
        from app.mail.engagement import summarize
        unrelated={**self.reply(),'refs':['unrelated@example.test']}
        result=summarize([self.sent,unrelated])
        self.assertEqual(result['non_auto_replied_contacts'],0)
    def test_promotion_without_business_target_is_not_outreach(self):
        from app.mail.engagement import summarize
        row={**self.sent,'business_lead_id':None,'raw_data':{'mail_classification':'promotion'}}
        self.assertEqual(summarize([row])['sent_messages'],0)
    def test_denominator_uses_to_only_and_excludes_cc_and_self(self):
        from app.mail.engagement import summarize
        row={**self.sent,'recipient_emails':['client@example.test','cc@example.test','own@example.test'],
            'raw_data':{'address_headers_v1':{'to':['client@example.test','own@example.test'],
                'cc':['cc@example.test']}}}
        result=summarize([row])
        self.assertEqual(result['sent_contacts'],1)
        self.assertEqual(result['unverified_address_roles'],0)
    def test_legacy_mail_without_headers_is_counted_but_flagged(self):
        from app.mail.engagement import summarize
        result=summarize([self.sent])
        self.assertEqual(result['sent_contacts'],1)
        self.assertEqual(result['unverified_address_roles'],1)
