import copy,unittest
from lead_scoring.extraction_guard import apply_guard
from lead_scoring.tests.test_icp_current import sample,DOCS

class GuardTests(unittest.TestCase):
 def test_shipping_alone_does_not_confirm_channel(self):
  r=self.raw();r['channel_operations']={'state':'确认符合','basis':'shipping_only','evidence':r['identity']['evidence']}
  self.assertEqual(apply_guard(r,DOCS)[0]['channel_operations']['state'],'未知')
 def raw(self):
  r=sample()
  for k in ('peptide_raw_material','channel_operations','downstream_coverage','quality_risk'):r[k]={'state':'未知','evidence':[]}
  return r
 def test_current_supplier_is_not_a_new_request(self):
  r=self.raw();r['demand']={'value':'strong','basis':'existing_supplier','evidence':copy.deepcopy(r['identity']['evidence'])}
  guarded,tasks=apply_guard(r,DOCS)
  self.assertEqual(guarded['demand']['value'],'unknown');self.assertEqual(r['demand']['value'],'strong');self.assertTrue(tasks)
 def test_local_contract_does_not_block_whole_company(self):
  r=self.raw();r['procurement_adverse'].update(state='确认符合',scope='specific_product')
  self.assertEqual(apply_guard(r,DOCS)[0]['procurement_adverse']['state'],'未知')
 def test_subject_unknown_cannot_borrow_capability(self):
  r=self.raw();r['identity']['state']='未知'
  self.assertEqual(apply_guard(r,DOCS)[0]['industry']['state'],'未知')
 def test_empty_json_is_a_contract_failure_not_b2(self):
  with self.assertRaises(ValueError):apply_guard({},DOCS)
 def test_valid_explicit_demand_preserved(self):
  r=self.raw();r['demand']={'value':'strong','basis':'supplier_search','evidence':copy.deepcopy(r['identity']['evidence'])}
  self.assertEqual(apply_guard(r,DOCS)[0]['demand']['value'],'strong')
 def test_other_business_is_not_a_hard_negative(self):
  r=self.raw();r['industry'].update(state='确认不符合',negative_basis='other_business_only')
  guarded,tasks=apply_guard(r,DOCS);self.assertEqual(guarded['industry']['state'],'未知');self.assertTrue(tasks)
