import unittest
from deploy.lead_scoring.icp import grade
from deploy.lead_scoring.extraction_guard import apply_guard
from lead_scoring.tests.test_extraction_guard import GuardTests
from lead_scoring.tests.test_icp_current import DOCS
class MultiRoleTests(unittest.TestCase):
 def fixture(self):
  r=GuardTests().raw();r['role']={'value':'manufacturer','evidence':r['identity']['evidence']}
  for k in ['peptide_raw_material','downstream_coverage','bulk_professional_supply']:
   r[k]={'state':'确认符合','evidence':r['identity']['evidence']}
  r['bulk_professional_supply']['basis']='bulk_api_supply'
  r['roles']=[{'value':'manufacturer','state':'确认符合','evidence':r['identity']['evidence']},{'value':'wholesaler','state':'确认符合','evidence':r['identity']['evidence']}]
  r['external_sourcing']={'state':'未知','evidence':[]}
  return r
 def test_combined_roles_structural_a_without_claiming_purchase(self):
  r=self.fixture();d=grade(r,DOCS)
  self.assertEqual(d['subgrade'],'A');self.assertEqual(d['qualification_path'],'professional_bulk_supply')
  self.assertEqual(r['external_sourcing']['state'],'未知');self.assertEqual(len(d['validated_roles']),2)
 def test_missing_bulk_evidence_no_automatic_upgrade(self):
  r=self.fixture();r.pop('bulk_professional_supply');self.assertEqual(grade(r,DOCS)['subgrade'],'B1')
 def test_no_professional_downstream_no_upgrade(self):
  r=self.fixture();r['downstream_coverage']['state']='未知';self.assertEqual(grade(r,DOCS)['subgrade'],'B1')
 def test_no_identity_no_upgrade(self):
  r=self.fixture();r['identity']['state']='未知';self.assertEqual(grade(r,DOCS)['subgrade'],'B2')
 def test_bad_quote_does_not_upgrade(self):
  r=self.fixture();r['bulk_professional_supply']['evidence']=[{'doc_id':'D1','quote':'not in original'}];self.assertEqual(grade(r,DOCS)['subgrade'],'B1')
 def test_true_channel_s_unchanged(self):
  r=self.fixture();r['channel_operations']={'state':'确认符合','evidence':r['identity']['evidence']};self.assertEqual(grade(r,DOCS)['subgrade'],'S')
 def test_retail_basis_is_not_professional_bulk(self):
  r=self.fixture();r['bulk_professional_supply']['basis']='retail'
  checked,_=apply_guard(r,DOCS);self.assertEqual(checked['bulk_professional_supply']['state'],'未知');self.assertEqual(grade(checked,DOCS)['subgrade'],'B1')
 def test_adverse_route_precedes_structural_a(self):
  r=self.fixture();r['procurement_adverse']={'state':'确认符合','scope':'target_path','evidence':r['identity']['evidence']}
  self.assertEqual(grade(r,DOCS)['subgrade'],'B3')
 def test_explicit_no_external_source_blocks_new_api_a_path(self):
  r=self.fixture();r['external_sourcing']={'state':'确认不符合','evidence':r['identity']['evidence']}
  self.assertEqual(grade(r,DOCS)['subgrade'],'B1')
