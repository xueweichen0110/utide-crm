import unittest
from unittest.mock import MagicMock,patch
from app.mail import webhook_sync as w

class SubmissionTests(unittest.TestCase):
 def test_later_link_updates_pending_row_instead_of_new_row(self):
  row={'id':7,'raw_data':{}}
  def save(conn,kind,identifier,marker):
   row['raw_data']['mail_crm_projection']={w.KEY:dict(marker)}
  def render(cur,kind,current,*args):
   return {'fmH4ne':'MF-00000007','frgvnG':'Example' if current.get('lead_id') else '',
           'fs6udm':'待回复' if current.get('lead_id') else '待关联｜待回复'}
  def link(cur,principal,current,mailbox):row['lead_id']=3
  with patch.dict('os.environ',{},clear=True),patch.object(w,'load',side_effect=lambda *_:dict(row)),patch.object(w,'load_principal',return_value=object()),patch('app.mail.followup_scope.in_followup_scope',return_value=True),patch('app.mail.business_screening.projection_gate',return_value=True),patch('app.mail.lead_link.candidates',side_effect=[([],[]),([{'id':3}],[])]),patch('app.mail.lead_link.link_one',side_effect=link),patch.object(w,'payload',side_effect=render),patch.object(w,'authorized',return_value='box'),patch.object(w,'persist',side_effect=save),patch.object(w,'send_add_record',return_value='original-row') as add,patch.object(w,'send_update_record') as update:
   first=w.process(MagicMock(),MagicMock(),'mail',7,'sales','box',('https://example.test','target',{}, {}, {}),True)
   second=w.process(MagicMock(),MagicMock(),'mail',7,'sales','box',('https://example.test','target',{}, {}, {}),True)
  self.assertEqual(first['association_state'],'unmatched');self.assertEqual(second['association_state'],'matched')
  add.assert_called_once();update.assert_called_once();self.assertEqual(update.call_args.args[1],'original-row')
 def run_case(self,marker=None,values=None,error=None):
  conn=MagicMock();cur=MagicMock();row={'id':7,'lead_id':3,'raw_data':{'mail_crm_projection':{w.KEY:marker}} if marker else {}}
  values=values or {'fmH4ne':'MF-00000007'}
  with patch.object(w,'load',return_value=row),patch.object(w,'payload',return_value=values),patch.object(w,'authorized',return_value='box'),patch.object(w,'persist') as persist,patch('app.mail.followup_scope.in_followup_scope',return_value=True),patch('app.mail.business_screening.projection_gate',return_value=True),patch.object(w,'send_add_record',return_value='remote-7',side_effect=error) as add,patch.object(w,'send_update_record') as update:
   outcome=w.process(conn,cur,'mail',7,'sales','box',('https://example.test/hook','target',{}, {}, {}),True)
   return outcome,add.call_args_list,update.call_args_list,persist.call_count
 def test_first_add_once(self):
  result,add,update,persist=self.run_case();self.assertEqual(result['state'],'submitted_unverified');self.assertEqual(len(add),1);self.assertEqual(update,[]);self.assertEqual(persist,2)
 def test_repeat_unchanged_no_write(self):
  marker={'target':'target','state':'submitted_unverified','record_id':'remote-7','payload_hash':w.digest({'fmH4ne':'MF-00000007'})}
  result,add,update,persist=self.run_case(marker);self.assertEqual(result['state'],'unchanged');self.assertFalse(add or update);self.assertEqual(persist,0)
 def test_changed_updates_original_record(self):
  marker={'target':'target','state':'submitted_unverified','record_id':'remote-7','payload_hash':'old'}
  result,add,update,persist=self.run_case(marker);self.assertFalse(add);self.assertEqual(update[0].args[1],'remote-7')
 def test_unknown_never_retries(self):
  marker={'target':'target','state':'outcome_unknown','record_id':'remote-7'}
  result,add,update,persist=self.run_case(marker);self.assertEqual(result['state'],'blocked_uncertain');self.assertFalse(add or update)
 def test_timeout_quarantines(self):
  result,add,update,persist=self.run_case(error=TimeoutError());self.assertEqual(result['state'],'outcome_unknown');self.assertEqual(len(add),1)


 def test_unsent_scope_no_remote_write(self):
  conn=MagicMock();cur=MagicMock()
  with patch.object(w,'load',return_value={'id':7}),patch('app.mail.followup_scope.in_followup_scope',return_value=False),patch.object(w,'send_add_record') as add:
   result=w.process(conn,cur,'mail',7,'sales','box',('https://example.test/hook','target',{}, {}, {}),True)
  self.assertEqual(result['state'],'not_projected_unsent_or_unanchored');add.assert_not_called()
 def test_unmatched_or_ambiguous_business_mail_writes_without_auto_link(self):
  for candidate_rows,expected in [([], 'unmatched'),([{'id':3},{'id':4}], 'needs_review')]:
   with patch.object(w,'load',return_value={'id':7}),patch.object(w,'load_principal',return_value=object()),patch('app.mail.followup_scope.in_followup_scope',return_value=True),patch('app.mail.business_screening.projection_gate',return_value=True),patch('app.mail.lead_link.candidates',return_value=(candidate_rows,[])),patch('app.mail.lead_link.link_one') as link,patch.object(w,'payload',return_value={'fmH4ne':'MF-00000007','fs6udm':'待关联｜待回复'}),patch.object(w,'authorized',return_value='box'),patch.object(w,'persist'),patch.object(w,'send_add_record',return_value='remote-7') as add,patch.object(w,'send_update_record') as update:
    result=w.process(MagicMock(),MagicMock(),'mail',7,'sales','box',('https://example.test/hook','target',{}, {}, {}),True)
   self.assertEqual(result['state'],'submitted_unverified');self.assertEqual(result['association_state'],expected);add.assert_called_once();update.assert_not_called();link.assert_not_called()

 def test_excluded_test_account_never_calls_database_or_webhook(self):
  with patch.dict('os.environ',{'UTIDE_MAIL_WEBHOOK_EXCLUDED_ACTORS':'nep'}),patch.object(w,'load') as load,patch.object(w,'send_add_record') as add:
   result=w.process(MagicMock(),MagicMock(),'mail',7,'nep','box',None,True)
  self.assertEqual(result['state'],'not_projected_excluded_actor');load.assert_not_called();add.assert_not_called()
