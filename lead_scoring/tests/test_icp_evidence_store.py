import unittest
from lead_scoring.evidence_store import build_snapshot, make_payload, changed_fields

DOCS=[{'id':'D1','url':'https://example.org','text':'Company makes peptides. Other text.'},
      {'id':'D2','url':'https://example.org','text':'Company makes peptides. Other text.'}]
RAW={'industry':{'state':'矛盾','evidence':[{'doc_id':'D1','quote':'Company makes peptides.'}]},
     'identity':{'state':'未知','evidence':[]},
     'uncovered_signals':[{'signal':'new path','evidence':[{'doc_id':'D2','quote':'Other text.'}]}]}

class EvidenceTests(unittest.TestCase):
 def test_dedup_and_backtrack(self):
  s=build_snapshot('Example',DOCS,RAW)
  self.assertEqual(len(s['documents']),1)
  self.assertEqual(s['fields']['industry']['value'],'矛盾')
  for e in s['evidence'].values():
   self.assertEqual(s['documents'][e['document_id']]['text'][e['start']:e['end']],e['quote'])
 def test_invalid_not_deleted(self):
  s=build_snapshot('Example',DOCS,{'industry':{'state':'确认符合','evidence':[{'doc_id':'D1','quote':'invented'}]}})
  self.assertEqual(s['fields']['industry']['value'],'未知')
  self.assertEqual(len(s['evidence']),1)
  self.assertFalse(next(iter(s['evidence'].values()))['valid'])
 def test_pinned_quotes_not_silently_cut(self):
  s=build_snapshot('Example',DOCS,RAW);p=make_payload(s,[],1)
  self.assertTrue(p['budget_exceeded'])
  self.assertTrue(any('Company makes peptides.'==x['quote'] for x in p['evidence']))
 def test_changed_fields_ignore_extra_raw_text(self):
  s=build_snapshot('Example',DOCS,RAW)
  self.assertEqual(changed_fields(s,s),[])
  newer=build_snapshot('Example',DOCS,{'identity':{'state':'确认符合','evidence':[{'doc_id':'D1','quote':'Company makes peptides.'}]}})
  self.assertIn('identity',changed_fields(s,newer))
 def test_long_document_retains_constraint_blocks(self):
  text=('Peptide manufacturing capabilities. '*100)+'Exclusive supply arrangements for selected APIs. '+('Other peptide services. '*100)+'We will begin rolling out across select global markets.'
  s=build_snapshot('Example',[{'id':'D1','url':'https://example.org','text':text}],{})
  p=make_payload(s,list(s['documents']),3500)
  body='\n'.join(v['text'] for v in p['new_passages'])
  self.assertIn('Exclusive supply arrangements',body)
  self.assertIn('rolling out across select global markets',body)
  self.assertLessEqual(max(len(v['text']) for v in p['new_passages']),900)
 def test_omitted_constraints_trigger_read(self):
  s=build_snapshot('Example',[{'id':'D1','url':'https://example.org','text':'Exclusive supply arrangements apply.'}],{})
  p=make_payload(s,list(s['documents']),1)
  self.assertTrue(p['requires_supplement'])

if __name__=='__main__':unittest.main()
