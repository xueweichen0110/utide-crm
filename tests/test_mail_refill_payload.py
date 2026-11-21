import unittest
from datetime import datetime,timezone
from unittest.mock import MagicMock,patch
from app.mail import webhook_sync as w

class PayloadTests(unittest.TestCase):
 def test_mail_type_distinguishes_first_outreach_and_inquiry(self):
  cur=MagicMock()
  cur.fetchone.return_value=None
  sent=self.row()
  self.assertEqual(w.business_mail_type(cur,sent,'业务邮件',['首次触达']),'首次触达')
  cur.fetchone.return_value={'id':1}
  self.assertEqual(w.business_mail_type(cur,sent,'业务邮件',['首次触达']),'业务邮件')
  received={'direction':'inbound','subject':'Question','body_text':'Please quote 10 units.'}
  self.assertEqual(w.business_mail_type(cur,received,'业务邮件',['询盘']),'询盘')
  self.assertEqual(w.business_mail_type(cur,{**received,'body_text':'Thanks\n> Please quote 10 units.'},
                                       '业务邮件',['询盘']),'业务邮件')
 def test_sent_status_uses_linked_reply_and_ignores_automatic_mail(self):
  row=self.row()
  cur=MagicMock()
  reply={'event_kind':'reply_unreviewed','raw_data':{},'sender_email':'alice@example.test',
         'received_at':datetime(2026,11,19,1,5,tzinfo=timezone.utc)}
  cur.__iter__.return_value=[reply]
  self.assertEqual(w.latest_confirmed_reply(cur,row),reply)
  self.assertEqual(cur.execute.call_args.args[1],
                   ('sales','sales@example.test',3,row['sent_at'],'<sent-7>',['alice@example.test']))
  cur.__iter__.return_value=[{**reply,'raw_data':{'mail_classification':'auto_reply'}}]
  self.assertIsNone(w.latest_confirmed_reply(cur,row))
  lead=dict(id=3,company_name='Example Bio',screening_id='LS-000003')
  with patch.object(w,'latest_confirmed_reply',return_value=reply), patch('app.mail.lead_link.linked_contact',return_value='Alice (alice@example.test)'):
   cells=self.render(row,lead)
   self.assertEqual(cells['fs6udm'],'已回复')
   self.assertEqual(cells['fygGha'],'2026-11-19 09:05')
   self.assertEqual(cells['fpT51d'],'Alice (alice@example.test)')

 def row(self):
  return dict(id=7,actor_userid='sales',mailbox='sales@example.test',direction='outbound',event_kind='sent',sent_at=datetime(2026,11,19,tzinfo=timezone.utc),lead_id=3,logical_key='logical',message_id='<sent-7>',subject='Peptide enquiry',body_text='Original body\nExact second line',sender_email='sales@example.test',recipient_emails=['alice@example.test'],raw_data={})
 def render(self,row,lead=None,n=1,body_limit=None,contacts=None,tier_options=None):
  cur=MagicMock();cur.fetchone.return_value={'n':n}
  cur.fetchall.return_value=[{'payload':{'contacts':contacts}}] if contacts else []
  env={} if body_limit is None else {'UTIDE_MAIL_CRM_BODY_LIMIT':str(body_limit)}
  with patch.object(w,'load_principal',return_value=object()),patch('app.mail.lead_link.visible_lead',return_value=lead),patch.dict('os.environ',env,clear=True):
   extra={'development_advice':'fxDldB'}
   options={'mail_type':['业务邮件'],'delivery_status':['待确认']}
   if tier_options is not None:
    extra['score_result_version']='fPvrR3'
    options['score_result_version']=tier_options
   return w.payload(cur,'mail',row,'sales',extra,options,{},'sales@example.test')
 def test_saved_tier_uses_verified_option_and_prefers_human_review(self):
  lead=dict(id=3,company_name='Example Bio',screening_id='LS-000003',
            human_lead_tier='B2',ai_lead_tier='A')
  self.assertEqual(self.render(self.row(),lead,tier_options=['A','B2'])['fPvrR3'],[{'text':'B2'}])
  self.assertNotIn('fPvrR3',self.render(self.row(),lead,tier_options=['A']))
 def test_real_project_encoder_preserve_mail_and_company(self):
  row=self.row();lead=dict(id=3,company_name='Example Bio',screening_id='LS-000003',next_action='Human approved advice')
  row['raw_data']['mail_lead_link']={'lead_id':3,'matched_address':'alice@example.test','contact_id':'alice'}
  values=self.render(row,lead,contacts=[{'name':'Alice','email':'alice@example.test','contact_id':'alice'}])
  self.assertEqual(values['frgvnG'],'Example Bio');self.assertEqual(values['ftcpaA'],'LS-000003')
  self.assertEqual(values['fCZyJZ'],'Alice (alice@example.test)')
  self.assertEqual(values['fNvB5V'],'2026-11-19 08:00')
  self.assertEqual(values['fmH4ne'],'MF-00000007');self.assertEqual(values['fnGHwD'],'<sent-7>')
  self.assertEqual(values['f6aNwU'],row['body_text']);self.assertEqual(values['fxDldB'],'Human approved advice')
  self.assertNotIn('mail_classification',row['raw_data'])
 def test_inaccessible_lead_stops(self):
  with self.assertRaisesRegex(ValueError,'inaccessible'):self.render(self.row())
 def test_multiple_targets_stop(self):
  row=self.row();row['customer_id']=99
  with self.assertRaisesRegex(ValueError,'ambiguous'):self.render(row,dict(company_name='Example',screening_id='LS-3'))
 def test_duplicate_identity_stop(self):
  row=self.row();row['lead_id']=None
  with self.assertRaisesRegex(ValueError,'duplicate'):self.render(row,n=2)
 def test_unlinked_does_not_invent_company(self):
  row=self.row();row['lead_id']=None
  values=self.render(row);self.assertEqual(values.get('frgvnG',''),'');self.assertNotIn('ftcpaA',values)
  self.assertIn('待关联',values['fs6udm']);self.assertIn('待回复',values['fs6udm'])
 def test_explicit_larger_limit_preserves_full_body(self):
  row=self.row();row['lead_id']=None;row['body_text']='完整正文\n'*3000
  values=self.render(row,body_limit=30000)
  self.assertEqual(values['f6aNwU'],row['body_text'])
 def test_body_above_adjusted_limit_still_holds(self):
  row=self.row();row['lead_id']=None;row['body_text']='x'*30001
  with self.assertRaisesRegex(ValueError,'body exceeds'):
   self.render(row,body_limit=30000)
