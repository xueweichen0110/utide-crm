import unittest,json,hashlib
from lead_scoring.evidence_flow import run_flow

class FlowTests(unittest.TestCase):
 def test_bytes_are_not_treated_as_exact_input_tokens(self):
  def ask(step,payload,limit):
   if step=='extract':self.assertEqual(limit,12000)
   return ({'action':'ready'} if step=='triage' else {}),100
  r=run_flow({'company':'X','documents':[{'id':'D1','url':'https://example.org','text':'x'*55000}]},ask,lambda q:[],lambda u:{})
  self.assertEqual(r['status'],'completed')
 def test_channel_gap_search_after_extraction_within_existing_budget(self):
  queries=[];calls=[]
  raw={'identity':{'state':'确认符合'},'channel_operations':{'state':'确认符合'},'downstream_coverage':{'state':'确认符合'},'peptide_raw_material':{'state':'未知'}}
  def ask(step,payload,limit):
   calls.append(step)
   return ({'action':'ready'} if step=='triage' else raw),100
  r=run_flow({'company':'X','documents':[]},ask,lambda q:queries.append(q) or [{'url':'https://example.org/p','text':'peptide API'}],lambda u:{})
  self.assertEqual(queries,['X peptide API']);self.assertEqual(r['model_calls'],3);self.assertEqual(r['search_calls'],1)
 def test_ready_no_read_or_search(self):
  calls=[]
  def ask(step,payload,limit):
   calls.append(step)
   return ({'action':'ready'} if step=='triage' else {'identity':{}}),100
  r=run_flow({'company':'X','documents':[]},ask,lambda q:self.fail('search'),lambda u:self.fail('read'),finalize=lambda raw,docs:'done')
  self.assertEqual(calls,['triage','extract']);self.assertEqual(r['decision'],'done')
 def test_specific_page_read_before_search(self):
  seen=[];n=[0]
  def ask(step,payload,limit):
   if step=='triage':n[0]+=1;return {'action':'read','urls':['https://example.org/peptides']},100
   return {},100
  r=run_flow({'company':'X','documents':[{'id':'D1','url':'https://example.org/peptides','text':'title clue'}]},ask,lambda q:self.fail('search'),lambda u:(seen.append(u) or {'url':u,'text':'Evidence body'}),finalize=lambda raw,docs:'done')
  self.assertEqual(len(seen),1);self.assertEqual(r['search_calls'],0);self.assertEqual(r['decision'],'done')
 def test_unknown_url_is_never_read(self):
  def ask(step,payload,limit):return ({'action':'read','urls':['https://invented.example/path']} if step=='triage' else {}),100
  r=run_flow({'company':'X','documents':[]},ask,lambda q:[],lambda u:self.fail('invented URL'),finalize=lambda raw,docs:'done')
  self.assertEqual(r['read_calls'],0)
 def test_budget_stops_before_model(self):
  r=run_flow({'company':'X','documents':[]},lambda *a:self.fail('budget'),lambda q:[],lambda u:{},token_budget=1,finalize=lambda raw,docs:'done')
  self.assertEqual(r['model_calls'],0);self.assertEqual(r['status'],'budget_exhausted')
 def test_search_and_pages_bounded(self):
  def ask(step,payload,limit):return ({'action':'search','query':'X peptide'} if step=='triage' else {}),100
  r=run_flow({'company':'X','documents':[]},ask,lambda q:[{'url':'https://example.org/1','text':'x'}],lambda u:{'text':'body'},finalize=lambda raw,docs:'done')
  self.assertEqual(r['search_calls'],1);self.assertLessEqual(r['model_calls'],3)
 def test_same_evidence_reuses_fields(self):
  evidence={'company':'X','documents':[]}
  value=hashlib.sha256(json.dumps(evidence,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
  def ask(step,payload,limit):
   self.assertEqual(step,'triage');return {'action':'ready'},100
  r=run_flow(evidence,ask,lambda q:[],lambda u:{},cached_raw={'saved':True},cached_evidence_hash=value,finalize=lambda raw,docs:raw)
  self.assertEqual(r['model_calls'],1);self.assertTrue(r['decision']['saved'])

if __name__=='__main__':unittest.main()
