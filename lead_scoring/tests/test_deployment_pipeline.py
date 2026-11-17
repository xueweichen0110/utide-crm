import unittest,tempfile
from pathlib import Path
from deploy.lead_scoring.pipeline import run_company, validate_config, public_url
class PipelineTests(unittest.TestCase):
 def test_missing_config(self):
  with self.assertRaises(ValueError):validate_config({})
 def test_private_url(self):
  with self.assertRaises(ValueError):public_url('http://127.0.0.1/')
 def test_offline_flow_resume(self):
  from lead_scoring.tests.test_icp_current import DOCS
  from lead_scoring.tests.test_extraction_guard import GuardTests
  sample=GuardTests().raw
  class Provider:
   calls=0
   def search(self,q):self.calls+=1;return [dict(d,url="https://example.com") for d in DOCS]
   def read(self,u):return {}
   def ask(self,step,prompt,payload,limit):
    self.calls+=1
    return ({'action':'ready'} if step=='triage' else sample()),20
  p=Provider();base=Path('artifacts/pipeline-tests');base.mkdir(exist_ok=True)
  with tempfile.TemporaryDirectory(dir=base) as d:
   r=run_company('Example',Path(d),p);count=p.calls
   self.assertEqual(r['status'],'completed');self.assertIn('decision',r);self.assertIn('next_step',r)
   self.assertEqual(run_company('Example',Path(d),p),r);self.assertEqual(p.calls,count)

class PipelineRecoveryTests(unittest.TestCase):
 def test_failed_extraction_resumes_cached_search(self):
  from lead_scoring.tests.test_icp_current import DOCS
  from lead_scoring.tests.test_extraction_guard import GuardTests
  class Provider:
   searches=0;failed=False
   def search(self,q):self.searches+=1;return [dict(d,url='https://example.com') for d in DOCS]
   def read(self,u):return {}
   def ask(self,step,prompt,payload,limit):
    if step=='triage':return {'action':'ready'},20
    if step=='extract' and not self.failed:self.failed=True;raise TimeoutError()
    return GuardTests().raw(),20
  base=Path('artifacts/pipeline-tests');base.mkdir(exist_ok=True);p=Provider()
  with tempfile.TemporaryDirectory(dir=base) as folder:
   with self.assertRaises(TimeoutError):run_company('Example',Path(folder),p)
   result=run_company('Example',Path(folder),p)
   self.assertEqual(result['status'],'completed');self.assertEqual(p.searches,1)
 def test_resume_rejects_other_company(self):
  import json
  base=Path('artifacts/pipeline-tests');base.mkdir(exist_ok=True)
  with tempfile.TemporaryDirectory(dir=base) as folder:
   (Path(folder)/'run.json').write_text(json.dumps({'fingerprint':'different'}))
   with self.assertRaises(ValueError):run_company('Example',Path(folder),None)
 def test_high_thinking_review_executes_without_overwriting_grade(self):
  from lead_scoring.tests.test_icp_current import DOCS
  from lead_scoring.tests.test_extraction_guard import GuardTests
  class Provider:
   steps=[]
   def search(self,q):return [dict(d,url='https://example.com') for d in DOCS]
   def read(self,u):return {}
   def ask(self,step,prompt,payload,limit):
    self.steps.append(step)
    if step=='triage':return {'action':'ready'},20
    if step=='complex_review':return {'findings':[]},20
    raw=GuardTests().raw();raw['identity']['state']='矛盾';raw['identity']['evidence']*=2
    return raw,20
  base=Path('artifacts/pipeline-tests');base.mkdir(exist_ok=True);p=Provider()
  with tempfile.TemporaryDirectory(dir=base) as folder:
   r=run_company('Example',Path(folder),p)
   self.assertIn('complex_review',p.steps)
   self.assertFalse(r['complex_review']['automatically_applied'])
   self.assertEqual(r['decision']['subgrade'],'B2')

class ResearchClueTests(unittest.TestCase):
 def test_candidate_site_is_read_and_does_not_itself_confirm_identity(self):
  from lead_scoring.tests.test_icp_current import DOCS
  from lead_scoring.tests.test_extraction_guard import GuardTests
  class Provider:
   reads=[];payloads=[]
   def search(self,q):return [dict(d,url='https://other.test') for d in DOCS]
   def read(self,u):self.reads.append(u);return {'url':u,'text':'Candidate only'}
   def ask(self,step,prompt,payload,limit):
    self.payloads.append(payload)
    if step=='triage':return {'action':'ready'},10
    if step=='identity_query':return {'query':'Example entity official'},10
    raw=GuardTests().raw();raw['identity']={'state':'未知','evidence':[]};return raw,10
  base=Path('artifacts/pipeline-tests');base.mkdir(exist_ok=True);p=Provider()
  with tempfile.TemporaryDirectory(dir=base) as d:
   r=run_company('Example',Path(d),p,clues={'website':'https://candidate.test','notes':'old grade A'})
   self.assertIn('https://candidate.test',p.reads)
   self.assertEqual(r['decision']['subgrade'],'B2')
   self.assertIn('identity_recovery',r)
   self.assertEqual(r['input_clues']['website'],'https://candidate.test')
