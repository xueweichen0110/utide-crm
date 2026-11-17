import unittest
from lead_scoring.icp_context import evaluate
from lead_scoring.tests.test_icp_current import sample,DOCS

class ContextTests(unittest.TestCase):
 def test_review_task_distinguishes_evidence_and_entity(self):
  raw=self.signal();raw['uncovered_signals'][0]['evidence'][0]['quote']='invented'
  r=evaluate(raw,DOCS,[{'signal_index':0,'category':'quality_credentials'}])
  self.assertEqual(r['review_tasks'][0]['type'],'evidence_repair')
  r=evaluate(self.signal(),DOCS,[{'signal_index':0,'category':'entity_conflict'}])
  self.assertEqual(r['review_tasks'][0]['type'],'entity_verification')
 def test_additional_fields_do_not_change_grade(self):
  for category in ('entity_relationships','business_roles','organizational_size'):
   r=evaluate(self.signal(),DOCS,[{'signal_index':0,'category':category}])
   self.assertEqual(r['subgrade'],'B1');self.assertFalse(r['needs_arbitration'])
 def test_shared_field_dictionary_in_both_prompts(self):
  from lead_scoring.icp import PROMPT
  from scripts.rescore_v27_context import PROMPT as CONTEXT
  for prompt in (PROMPT,CONTEXT):
   self.assertIn('organizational_size',prompt)
   self.assertIn('会员不等于实际采购关系',prompt)
 def signal(self):
  raw=sample();raw['uncovered_signals']=[{'signal':'certification','evidence':raw['identity']['evidence']}];return raw
 def test_routine_preserved_without_arbitration(self):
  r=evaluate(self.signal(),DOCS,[{'signal_index':0,'category':'quality_credentials'}])
  self.assertEqual(r['subgrade'],'B1');self.assertFalse(r['needs_arbitration']);self.assertEqual(len(r['context_fields']),1)
 def test_critical_not_suppressed(self):
  self.assertTrue(evaluate(self.signal(),DOCS,[{'signal_index':0,'category':'entity_conflict'}])['needs_arbitration'])
 def test_missing_or_invalid_classification_not_suppressed(self):
  for rows in ([],[{'signal_index':0,'category':'unregistered'}]):self.assertTrue(evaluate(self.signal(),DOCS,rows)['needs_arbitration'])
 def test_invalid_quote_kept_for_review(self):
  raw=self.signal();raw['uncovered_signals'][0]['evidence'][0]['quote']='invented'
  self.assertTrue(evaluate(raw,DOCS,[{'signal_index':0,'category':'quality_credentials'}])['needs_arbitration'])
 def test_b3_always_review(self):
  raw=sample();raw['procurement_adverse']['state']='确认符合'
  r=evaluate(raw,DOCS,[]);self.assertEqual(r['subgrade'],'B3');self.assertTrue(r['needs_arbitration'])
if __name__=='__main__':unittest.main()
