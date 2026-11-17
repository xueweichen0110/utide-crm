import copy, unittest
from deploy.lead_scoring.identity_evidence import reconcile_identity

class IdentityEvidenceTests(unittest.TestCase):
 def setUp(self):
  self.docs=[{'id':'D1','url':'https://example.com','text':'Example legal company.'}]
  self.raw={'identity':{'state':'确认符合','evidence':[{'doc_id':'D1','quote':'Example legal company.'}]}}
  _,self.snapshot,_=reconcile_identity('Example',self.raw,self.docs)
 def test_same_evidence_omission_reuses(self):
  out,_,audit=reconcile_identity('Example',{'identity':{'state':'未知','evidence':[]}},self.docs,self.snapshot)
  self.assertEqual(out['identity'],self.raw['identity']);self.assertEqual(audit['action'],'reused')
 def test_changed_evidence_or_company_cannot_reuse(self):
  for company,docs in [('Other',self.docs),('Example',self.docs+[{'id':'D2','text':'Other company.'}])]:
   out,_,audit=reconcile_identity(company,{'identity':{'state':'未知','evidence':[]}},docs,self.snapshot)
   self.assertEqual(out['identity']['state'],'未知');self.assertEqual(audit['action'],'review_required')
 def test_conflict_and_evidenced_unknown_not_overridden(self):
  for state in ['矛盾','确认不符合','未知']:
   current=copy.deepcopy(self.raw);current['identity']['state']=state
   out,_,audit=reconcile_identity('Example',current,self.docs,self.snapshot)
   self.assertEqual(out,current);self.assertEqual(audit['action'],'review_required')
 def test_invalid_quote_not_saved(self):
  self.raw['identity']['evidence'][0]['quote']='invented'
  _,snapshot,_=reconcile_identity('Example',self.raw,self.docs)
  self.assertIsNone(snapshot)
 def test_source_and_time_preserved(self):
  _,snapshot,_=reconcile_identity('Example',{'identity':{'state':'未知','evidence':[]}},self.docs,self.snapshot)
  self.assertEqual(snapshot,self.snapshot)
