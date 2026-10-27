import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from scripts.diagnose_research_cache import cached_search


class ResearchCacheDiagnosticsTests(unittest.TestCase):
    def test_missing_ledger_is_not_created(self):
        with tempfile.TemporaryDirectory() as folder:
            result=cached_search(folder,'actor','batch',{'id':7,'row_number':4,'input':{'company_name':'Example'}})
            self.assertFalse(result['ledger_exists'])
            self.assertEqual(list(Path(folder).iterdir()),[])

    def test_report_reads_the_actual_scoped_cache_without_changing_it(self):
        with tempfile.TemporaryDirectory() as folder:
            h=lambda s:hashlib.sha256(s.encode()).hexdigest()
            scope=json.dumps(['actor','batch:batch','7:Example'],separators=(',',':'))
            path=Path(folder)/'.private/mail_research'/h('actor')[:32]/(h('search\n'+scope)+'.json')
            path.parent.mkdir(parents=True)
            state={'used':2,'entries':{'example example contacts':{'success':True,'data':{'web':[
                {'title':'Unrelated','url':'https://public.test','description':'sensitive-long-page','score':0.9}]}}}}
            path.write_text(json.dumps(state),encoding='utf-8');before=path.read_bytes()
            result=cached_search(folder,'actor','batch',{'id':7,'row_number':4,'input':{'company_name':'Example'}})
            self.assertEqual(result['used'],2)
            self.assertEqual(result['entries'][0]['query'],'example example contacts')
            self.assertFalse(result['entries'][0]['results'][0]['company_literal_in_title'])
            self.assertNotIn('sensitive-long-page',json.dumps(result))
            self.assertEqual(path.read_bytes(),before)
