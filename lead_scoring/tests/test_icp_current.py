import copy
import unittest
from lead_scoring.icp import grade

DOCS=[{'id':'D1','text':'Verified company evidence. Explicit contrary evidence.'}]
def sample():
 ref=[{'doc_id':'D1','quote':'Verified company evidence.'}]
 f=lambda s:{'state':s,'evidence':copy.deepcopy(ref)}
 return dict(identity=f('确认符合'),industry=f('确认符合'),business_model=f('确认符合'),
             procurement_adverse=f('未知'),role={'value':'unknown','evidence':[]},
             demand={'value':'unknown','evidence':[]},uncovered_signals=[])

class ICPTests(unittest.TestCase):
 def channel_sample(self):
  j=sample()
  for k in ('peptide_raw_material','channel_operations','downstream_coverage'):
   j[k]=copy.deepcopy(j['identity'])
  return j
 def test_channel_s_requires_all_three_evidenced_facts(self):
  j=self.channel_sample();self.assertEqual(grade(j,DOCS)['id'],'channel_structural')
  for k in ('peptide_raw_material','channel_operations','downstream_coverage'):
   for state in ('未知','确认不符合','矛盾'):
    r=copy.deepcopy(j);r[k]['state']=state
    self.assertNotEqual(grade(r,DOCS)['grade'],'S')
  j['channel_operations']['evidence'][0]['quote']='invented'
  self.assertNotEqual(grade(j,DOCS)['grade'],'S')
 def test_channel_s_does_not_override_hard_gates(self):
  j=self.channel_sample();j['industry']['state']='未知'
  self.assertEqual(grade(j,DOCS)['subgrade'],'B2')
  j=self.channel_sample();j['procurement_adverse']['state']='确认符合'
  self.assertEqual(grade(j,DOCS)['subgrade'],'B3')
 def test_quality_risk_independent_of_grade(self):
  j=self.channel_sample();j['quality_risk']=copy.deepcopy(j['identity'])
  r=grade(j,DOCS);self.assertEqual(r['grade'],'S');self.assertTrue(r['quality_review_required'])
 def test_rules(self):
  j=sample();self.assertEqual(grade(j,DOCS)['subgrade'],'B1')
  j['industry']['state']='未知';self.assertEqual(grade(j,DOCS)['subgrade'],'B2')
  j['industry']['state']='确认不符合';self.assertEqual(grade(j,DOCS)['grade'],'C')
  j['business_model']['state']='矛盾';self.assertEqual(grade(j,DOCS)['subgrade'],'B2')
 def test_prior_and_need(self):
  j=sample();j['role']={'value':'distributor','evidence':j['identity']['evidence']}
  self.assertEqual(grade(j,DOCS)['grade'],'A')
  j['demand']={'value':'strong','evidence':j['identity']['evidence']}
  self.assertEqual(grade(j,DOCS)['grade'],'S')
  j['procurement_adverse']['state']='确认符合'
  self.assertEqual(grade(j,DOCS)['subgrade'],'B3')
 def test_invalid_negative_not_c(self):
  j=sample();j['industry']={'state':'确认不符合','evidence':[{'doc_id':'D2','quote':'Invented'}]}
  self.assertEqual(grade(j,DOCS)['subgrade'],'B2')
 def test_uncovered_keeps_grade_and_stops_automation(self):
  j=sample();j['uncovered_signals']=[{'signal':'new','evidence':j['identity']['evidence']}]
  r=grade(j,DOCS);self.assertEqual(r['subgrade'],'B1');self.assertTrue(r['needs_arbitration']);self.assertFalse(r['automatic_contact'])
 def test_determinism(self):
  j=sample();self.assertEqual(len({str(grade(j,DOCS)) for _ in range(10)}),1)

if __name__=='__main__':unittest.main()
