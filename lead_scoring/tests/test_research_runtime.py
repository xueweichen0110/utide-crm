import unittest,json
import urllib.error
from unittest.mock import patch
from lead_scoring.research_runtime import parse_json,iqs_search,model_stage_options

class RuntimeTests(unittest.TestCase):
 def test_stage_budget_policy(self):
  self.assertEqual(model_stage_options('triage',6000)['max_tokens'],1800)
  self.assertEqual(model_stage_options('triage',6000)['extra_body']['thinking']['type'],'disabled')
  self.assertEqual(model_stage_options('extract',12000)['reasoning_effort'],'low')
  self.assertEqual(model_stage_options('extract',12000)['extra_body']['thinking']['type'],'enabled')
 def test_complex_review_keeps_high_thinking(self):
  self.assertEqual(model_stage_options('complex_review',24000)['reasoning_effort'],'high')
  self.assertEqual(model_stage_options('complex_review',24000)['extra_body']['thinking']['type'],'enabled')
 def test_json_object_only(self):
  self.assertEqual(parse_json('```json\n{"ok":true}\n```'),{'ok':True})
  with self.assertRaises(ValueError):parse_json('[]')
 def test_iqs_preserves_request_contract(self):
  class Response:
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def read(self):return b'{"pageItems":[]}'
  with patch('lead_scoring.research_runtime.urllib.request.urlopen',return_value=Response()) as request:
   iqs_search('company peptide','test-placeholder','GlobalBasic',6)
   body=json.loads(request.call_args.args[0].data)
   self.assertEqual(body['engineType'],'GlobalBasic');self.assertEqual(body['advancedParams']['numResults'],'6');self.assertTrue(body['contents']['mainText'])
 def test_transient_network_error_gets_one_retry(self):
  class Response:
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def read(self):return b'{"pageItems":[]}'
  with patch('lead_scoring.research_runtime.urllib.request.urlopen',side_effect=[urllib.error.URLError('temporary'),Response()]) as call:
   self.assertEqual(iqs_search('test','placeholder','GlobalBasic',6)['pageItems'],[])
   self.assertEqual(call.call_count,2)

if __name__=='__main__':unittest.main()
