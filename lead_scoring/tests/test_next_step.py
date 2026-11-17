import copy, unittest
from deploy.lead_scoring import score
from deploy.lead_scoring.next_step import recommend
from lead_scoring.tests.test_extraction_guard import GuardTests
from lead_scoring.tests.test_icp_current import DOCS

class NextStepTests(unittest.TestCase):
 def fixture(self):
  r=GuardTests().raw();d={'validated_states':{'identity':'确认符合'},'subgrade':'A','needs_arbitration':False,'review_tasks':[]}
  return r,d
 def test_does_not_change_grade_or_facts(self):
  raw,d=self.fixture();before=copy.deepcopy((raw,d));out=recommend(raw,DOCS,d)
  self.assertEqual((raw,d),before);self.assertEqual(out['suggested_action']['code'],'identify_contact');self.assertFalse(out['automatic_contact'])
 def test_identity_first(self):
  raw,d=self.fixture();d['validated_states']['identity']='未知'
  out=recommend(raw,DOCS,d);self.assertEqual(out['suggested_action']['code'],'verify_identity');self.assertEqual(out['suggested_action']['target_functions'],[])
 def test_b2_b3_c(self):
  for level,action in [('B2','supplement_evidence'),('B3','review_evidence'),('C','review_exclusion')]:
   raw,d=self.fixture();d['subgrade']=level
   self.assertEqual(recommend(raw,DOCS,d)['suggested_action']['code'],action)
 def test_review_blocks_outreach(self):
  raw,d=self.fixture();d['needs_arbitration']=True;d['review_tasks']=[{'field':'quality_risk','reason':'verify scope'}]
  out=recommend(raw,DOCS,d);self.assertEqual(out['suggested_action']['code'],'review_evidence');self.assertEqual(out['suggested_action']['blocking_tasks'],d['review_tasks'])
 def test_invalid_quote_not_in_basis(self):
  raw,d=self.fixture();raw['industry']['evidence']=[{'doc_id':'D1','quote':'invented'}]
  out=recommend(raw,DOCS,d);self.assertFalse(any(x['field']=='industry' for x in out['basis']))
 def test_manufacturing_no_assumed_tt(self):
  raw,d=self.fixture();raw['role']={'value':'manufacturer','evidence':[]}
  out=recommend(raw,DOCS,d);self.assertIn('专项',out['cooperation_hypothesis']['text']);self.assertEqual(out['cooperation_hypothesis']['status'],'unconfirmed')
 def test_score_entry_has_recommendation(self):
  raw,_=self.fixture();out=score({'raw':raw,'documents':DOCS})
  self.assertIn('next_step',out)
