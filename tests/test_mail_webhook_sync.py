import unittest
from app.mail import webhook_sync as w
class Tests(unittest.TestCase):
 def test_target_change_blocks(self):
  self.assertEqual(w.action({'state':'submitted_unverified','target':'old','payload_hash':'h'},'new','h'),'blocked_target_changed')
 def test_unknown_blocks(self):
  for state in ('attempt_started','outcome_unknown'):
   self.assertEqual(w.action({'state':state,'target':'t'},'t','h'),'blocked_uncertain')
 def test_same_payload_skip(self):
  self.assertEqual(w.action({'state':'submitted_unverified','target':'t','payload_hash':'h','record_id':'r'},'t','h'),'unchanged')
 def test_changed_payload_update(self):
  self.assertEqual(w.action({'state':'submitted_unverified','target':'t','payload_hash':'old','record_id':'r'},'t','h'),'update')
 def test_unbound_never_updates(self):
  self.assertEqual(w.action({'state':'submitted_unverified','target':'t'},'t','h'),'blocked_uncertain')
 def test_deleted_binding_recreates_only_same_target(self):
  marker={'state':'remote_deleted','target':'t','deleted_record_id':'old','record_id':None}
  self.assertEqual(w.action(marker,'t','h'),'create')
  self.assertEqual(w.action(marker,'new','h'),'blocked_target_changed')
 def test_schema_reject_single_select(self):
  with self.assertRaises(ValueError):w.optional_fields({'development_advice':{'field_id':'x','type':'single_select'}})
 def test_payload_fingerprint_stable(self):
  self.assertEqual(w.digest({'b':1,'a':2}),w.digest({'a':2,'b':1}))
if __name__=='__main__':unittest.main()

class AdoptionTests(unittest.TestCase):
 def test_legacy_pending_create_only(self):
  self.assertIsNone(w.marker_for({},'t'))
  for state in ('creating','outcome_unknown','synced','needs_review'):
   with self.assertRaises(ValueError):w.marker_for({'state':state},'t')
 def test_legacy_record_target_requires_confirmation(self):
  from unittest.mock import patch
  old={w.FIRST:{'state':'submitted_unverified','record_id':'r'}}
  with patch.dict('os.environ',{},clear=True):
   with self.assertRaises(ValueError):w.marker_for(old,'t')
  with patch.dict('os.environ',{'UTIDE_MAIL_WEBHOOK_ADOPT_TARGET_SHA256':'t'},clear=True):
   self.assertEqual(w.marker_for(old,'t')['record_id'],'r')
 def test_unknown_first_submission_not_adopted(self):
  with self.assertRaises(ValueError):w.marker_for({w.FIRST:{'state':'outcome_unknown'}},'t')
 def test_disabled_no_connection(self):
  from unittest.mock import patch
  with patch.dict('os.environ',{},clear=True),patch.object(w,'get_connection',side_effect=AssertionError('unexpected DB')):
   self.assertEqual(w.run_once()['state'],'disabled')
