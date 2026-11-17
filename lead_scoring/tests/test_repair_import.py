import json,hashlib,tempfile,unittest
from pathlib import Path
from lead_scoring.repair_import import reviewed_record
from lead_scoring.tests.test_icp_current import sample,DOCS

class RepairImportTests(unittest.TestCase):
 def test_review_and_same_snapshot_required(self):
  with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[2]/'artifacts') as folder:
   p=Path(folder)/'input.json';p.write_text(json.dumps(dict(company='X',documents=DOCS)),encoding='utf-8')
   raw=sample()
   for k in ('peptide_raw_material','channel_operations','downstream_coverage','quality_risk'):raw[k]={'state':'未知','evidence':[]}
   c=dict(company='X',review_status='provisionally_usable',raw=raw,documents=DOCS,source_input_sha256=hashlib.sha256(p.read_bytes()).hexdigest())
   s=dict(company='X',row=1);r=reviewed_record(c,s,p,{'status':'error'})
   self.assertEqual(r['decision']['subgrade'],'B1');self.assertEqual(r['original_failure']['status'],'error')
   for key,value in [('review_status','hold'),('source_input_sha256','changed'),('company','Wrong')]:
    bad=dict(c,**{key:value})
    with self.assertRaises(ValueError):reviewed_record(bad,s,p,{})
   raw['industry']['state']='确认不符合'
   with self.assertRaisesRegex(ValueError,'negative_requires'):reviewed_record(c,s,p,{})
