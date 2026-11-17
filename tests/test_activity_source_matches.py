import unittest
from scripts.audit_activity_source_matches import classify
class ActivityMatchingTests(unittest.TestCase):
 def setUp(self):
  self.source={'act_id':'ACT-008','summary':'现场确认采购及稳定供货方案','feedback':'客户未下单需要后续确认'}
 def test_customer_alone_never_matches(self):
  self.assertEqual(classify(self.source,[{'id':291,'raw_text':'另一条活动'}])['state'],'missing_or_unproven')
 def test_exact_source_number_is_bounded(self):
  self.assertEqual(classify(self.source,[{'id':1,'notes':'ACT-0080'}])['state'],'missing_or_unproven')
  self.assertEqual(classify(self.source,[{'id':291,'notes':'来源 ACT-008；'}])['state'],'unique')
 def test_multiple_candidates_are_ambiguous(self):
  rows=[{'id':i,'raw_text':self.source['summary']+'；'+self.source['feedback']} for i in (1,2)]
  self.assertEqual(classify(self.source,rows)['state'],'ambiguous')
