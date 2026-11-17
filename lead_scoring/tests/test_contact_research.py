import unittest
from lead_scoring.public_contacts import contact_completion
from lead_scoring.contact_research import evidence_excerpt, accepted_plan

class DeepContactTests(unittest.TestCase):
 def test_tail_contact_retained(self):
  text='Introduction '*2000+'\nExample Paul Harper President pharper@example.com\n'
  self.assertIn('pharper@example.com',evidence_excerpt(text,2000))
 def test_arbitrary_url_and_duplicate_query_rejected(self):
  p=accepted_plan({'queries':['same','Example sourcing'],'read_urls':['https://evil.test','https://example.com/about']},['same'],['https://example.com/about'])
  self.assertEqual(p['queries'],['Example sourcing']);self.assertEqual(p['read_urls'],['https://example.com/about'])
 def test_general_mail_is_not_complete(self):
  self.assertEqual(contact_completion({'company_email':'info@example.com'}),'general_contact_only')
  self.assertEqual(contact_completion({'person_name':'Jane','person_title':'Sourcing','person_email':'jane@example.com'}),'named_contact')

class ResearchFlowTests(unittest.TestCase):
 def test_bounded_flow_without_commercial_tools(self):
  import json,tempfile
  from pathlib import Path
  from types import SimpleNamespace
  from lead_scoring.contact_research import research
  class Infra:
   DEFAULT_ENDPOINT='test'
   @staticmethod
   def iqs_search(*args):return {'pageItems':[{'link':'https://example.com/about','mainText':'Example Inc Jane Doe Procurement jane@example.com'}]}
   @staticmethod
   def parse_json(s):return json.loads(s)
  class Client:
   def __init__(self):self.chat=SimpleNamespace(completions=self);self.n=0
   def create(self,**kwargs):
    self.n+=1
    if self.n<3:raw={'queries':['Example Inc procurement email'],'read_urls':['https://not-observed.test']}
    else:
     q='Example Inc Jane Doe Procurement jane@example.com'
     raw={k:{'value':v,'evidence':[{'doc_id':'D1','quote':q}]} for k,v in [('person_name','Jane Doe'),('person_title','Procurement'),('person_email','jane@example.com')]}
    return SimpleNamespace(choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content=json.dumps(raw)))],usage=None)
  base=Path('artifacts/contact-research-offline-tests');base.mkdir(parents=True,exist_ok=True)
  with tempfile.TemporaryDirectory(dir=base) as folder:
   r=research('Example Inc','distributor',[],folder,Infra,{'IQS_API_KEY':'test'},Client())
   self.assertEqual(r['fields']['person_email'],'jane@example.com')
   self.assertLessEqual(r['usage']['iqs'],4)
   self.assertEqual(r['usage']['calls'],3)
   self.assertEqual(r['usage']['page_reads'],0)

class ContactEvidenceScopeTests(unittest.TestCase):
 def test_named_contact_same_official_page_context_is_preserved(self):
  from lead_scoring.public_contacts import validate
  text='Example Inc. Jane Doe, President. About our company. Contact jane@example.com'
  d={'id':'D1','url':'https://example.com/about','text':text}
  def f(v,q):return {'value':v,'evidence':[{'doc_id':'D1','quote':q}]}
  raw={'person_name':f('Jane Doe','Jane Doe, President'),'person_title':f('President','Jane Doe, President'),'person_email':f('jane@example.com','jane@example.com')}
  self.assertEqual(validate(raw,[d],company='Example Inc')['person_email'],'jane@example.com')
