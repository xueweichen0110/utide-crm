import unittest
from lead_scoring.complex_review import plan_review
from lead_scoring.tests.test_icp_current import sample,DOCS

class ComplexReviewTests(unittest.TestCase):
 def test_missing_evidence_needs_research_not_more_thinking(self):
  r=sample();r['identity']={'state':'未知','evidence':[]}
  p=plan_review(r,DOCS,{'subgrade':'B2','review_tasks':[{'type':'entity_verification'}]})
  self.assertEqual(p['action'],'supplement_evidence')
 def test_supported_identity_conflict_gets_high_review(self):
  r=sample();r['identity']['state']='矛盾';r['identity']['evidence']*=2
  p=plan_review(r,DOCS,{'subgrade':'B2','review_tasks':[]})
  self.assertEqual(p['action'],'high_thinking_review');self.assertIn('identity',p['fields'])
 def test_channel_scope_is_reviewed_without_changing_grade(self):
  r=sample();r['channel_operations']=r['identity'].copy()
  p=plan_review(r,DOCS,{'subgrade':'S','review_tasks':[{'type':'channel_scope_review','field':'channel_operations'}]})
  self.assertEqual(p['action'],'high_thinking_review');self.assertFalse(p['may_assign_grade'])
