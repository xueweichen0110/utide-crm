import unittest
from datetime import datetime,timezone
from app.mail.sync import parse_message
from email.message import EmailMessage

class MailFilteringTests(unittest.TestCase):
    def make(self,subject,body,**headers):
        m=EmailMessage();m['From']='notification@example.test';m['To']='own@example.test';m['Subject']=subject
        for key,value in headers.items():m[key.replace('_','-')]=value
        m.set_content(body);return m.as_bytes()
    def test_security_code_is_not_persistable_in_subject_or_body(self):
        result=parse_message(self.make('254185 is your Zoom verification code','Your verification code: 254185'),datetime.now(timezone.utc))
        self.assertNotIn('254185',str(result));self.assertEqual(result['body'],'')
        self.assertEqual(result['classification'],'security_notice')
    def test_bulk_promotion_is_excluded_but_thread_reply_is_preserved(self):
        raw=self.make('Special offers','Full advertising text',List_Unsubscribe='<mailto:unsubscribe@example.test>',Precedence='bulk')
        result=parse_message(raw,datetime.now(timezone.utc))
        self.assertEqual(result['classification'],'promotion');self.assertIn('Full advertising text',result['body'])
        reply=self.make('Re: Special offers','Client sourcing inquiry',List_Unsubscribe='<mailto:unsubscribe@example.test>',Precedence='bulk',In_Reply_To='<sent@example.test>')
        result=parse_message(reply,datetime.now(timezone.utc))
        self.assertEqual(result['classification'],'needs_review');self.assertIn('Client sourcing inquiry',result['body'])
    def test_unsubscribe_alone_does_not_filter_a_business_message(self):
        result=parse_message(self.make('Requested catalogue','Client answer',List_Unsubscribe='<mailto:unsubscribe@example.test>'),datetime.now(timezone.utc))
        self.assertEqual(result['classification'],'needs_review');self.assertIn('Client answer',result['body'])
    def test_business_subject_containing_verification_word_is_not_suppressed(self):
        result=parse_message(self.make('验证码服务采购询价','需要评估接口方案'),datetime.now(timezone.utc))
        self.assertEqual(result['classification'],'needs_review');self.assertIn('接口方案',result['body'])
