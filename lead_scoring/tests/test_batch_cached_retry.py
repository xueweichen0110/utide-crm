import json,tempfile,unittest,contextlib,io
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch,Mock
from scripts import run_v27_random20 as runner
from lead_scoring.tests.test_icp_current import sample,DOCS

class CachedRetryTests(unittest.TestCase):
 def exercise(self,finish):
  with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[2]/'artifacts') as folder:
   root=Path(folder);(root/'artifacts').mkdir();out=root/'artifacts/v27-random20-20261114-offline'
   (out/'1').mkdir(parents=True);manifest=root/'sample.json'
   rows=[{'row':1,'company':'X','screening_id':'X'}];manifest.write_text(json.dumps(rows),encoding='utf-8')
   (out/'sample.json').write_text(json.dumps(rows),encoding='utf-8');(out/'queries.json').write_text(json.dumps({'X':'X company'}),encoding='utf-8')
   (out/'results.json').write_text(json.dumps({'1':{'status':'error','reason':'model_output_truncated'}}),encoding='utf-8')
   (out/'1/extract-input.json').write_text(json.dumps({'company':'X','documents':DOCS}),encoding='utf-8')
   raw=sample()
   for k in ('peptide_raw_material','channel_operations','downstream_coverage','quality_risk'):raw[k]={'state':'未知','evidence':[]}
   usage=SimpleNamespace(total_tokens=42,model_dump=lambda:{'total_tokens':42,'prompt_tokens':20,'completion_tokens':22})
   client=Mock();client.with_options.return_value=client
   client.chat.completions.create.return_value=SimpleNamespace(id='offline-request',usage=usage,choices=[SimpleNamespace(finish_reason=finish,message=SimpleNamespace(content=json.dumps(raw)))])
   argv=['runner','--batch','offline','--sample-file',str(manifest)]
   with patch.object(runner,'ROOT',root),patch.object(runner,'OUT',out),patch.object(runner.infra.base.setup,'load_env'),patch.object(runner.infra.iqs,'load_env',return_value=({},'')),patch.object(runner.infra.base.fill,'client',return_value=client),patch.object(runner.infra.iqs,'iqs_search',side_effect=AssertionError('must not search cached error')),patch('sys.argv',argv),contextlib.redirect_stdout(io.StringIO()):
    runner.main();first=json.loads((out/'results.json').read_text(encoding='utf-8'))['1']
    runner.main()
   self.assertEqual(client.chat.completions.create.call_count,1)
   return first
 def test_failed_snapshot_recovers_without_search(self):
  r=self.exercise('stop');self.assertEqual(r['status'],'completed');self.assertEqual(r['cached_retry_count'],1)
 def test_persistent_length_is_bounded_and_not_graded_b2(self):
  r=self.exercise('length');self.assertEqual(r['status'],'error');self.assertNotIn('decision',r);self.assertEqual(r['cached_retry_count'],1)
