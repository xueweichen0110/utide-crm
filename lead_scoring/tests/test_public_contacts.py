import unittest
from lead_scoring.public_contacts import validate,route,eligible

class ContactTests(unittest.TestCase):
 def test_profile_name_in_title_and_role_in_same_profile_body(self):
  doc={'id':'D1','url':'https://www.linkedin.com/in/jane-example','title':'Jane Doe - Procurement Director','text':'Procurement Director at Example'}
  f=lambda v,q:{'value':v,'evidence':[{'doc_id':'D1','quote':q}]}
  r=validate({'person_name':f('Jane Doe',doc['title']),'person_title':f('Procurement Director',doc['text']),'person_linkedin':f(doc['url'],doc['url'])},[doc],company='Example Inc')
  self.assertEqual(r['person_name'],'Jane Doe');self.assertEqual(r['person_linkedin'],doc['url'])
  self.assertEqual(r['evidence'][0]['evidence'][0]['source_field'],'title')
 def test_same_profile_separate_quotes_and_metadata_url_are_preserved(self):
  doc={'id':'D1','url':'https://www.linkedin.com/in/jane-example','text':'Jane Doe - Procurement Director\nProcurement Director at Example · Experience: Example'}
  raw={'person_name':{'value':'Jane Doe','evidence':[{'doc_id':'D1','quote':'Jane Doe - Procurement Director'}]},
       'person_title':{'value':'Procurement Director','evidence':[{'doc_id':'D1','quote':'Procurement Director at Example'}]},
       'person_linkedin':{'value':doc['url'],'evidence':[{'doc_id':'D1','quote':doc['url']}]}}
  r=validate(raw,[doc],company='Example Inc')
  self.assertEqual(r['person_name'],'Jane Doe');self.assertEqual(r['person_linkedin'],doc['url'])
 def test_wrong_company_is_rejected(self):
  docs=[{'id':'D1','url':'https://other.com','text':'Other Corporation info@other.com'}]
  raw={'company_email':{'value':'info@other.com','evidence':[{'doc_id':'D1','quote':docs[0]['text']}]}}
  self.assertEqual(validate(raw,docs,company='Target Inc')['company_email'],'')
 def test_route_and_eligibility(self):
  self.assertIn('site:fda.gov',route('Example','503b')['queries'][0])
  self.assertIn('PIC',route('Example','503a')['queries'][0])
  self.assertIn('supplier registration',route('Example','cdmo')['queries'][0])
  self.assertTrue(eligible({'subgrade':'B1'}));self.assertFalse(eligible({'subgrade':'B2'}))
  self.assertFalse(eligible({'subgrade':'S','quality_review_required':True,'review_tasks':[{'type':'quality_review'}]}))
 def test_empty_stays_blank(self):
  r=validate({},[])
  self.assertEqual(r['person_name'],'');self.assertEqual(r['person_title'],'')
 def test_no_invented_email_or_company_phone_as_person(self):
  docs=[{'id':'D1','url':'https://example.com/contact','text':'Office phone +1 212 555 0100. info@example.com'}]
  raw={'company_email':{'value':'info@example.com','evidence':[{'doc_id':'D1','quote':'info@example.com'}]},
       'person_email':{'value':'buyer@example.com','evidence':[{'doc_id':'D1','quote':'info@example.com'}]},
       'person_phone':{'value':'+1 212 555 0100','evidence':[{'doc_id':'D1','quote':'Office phone +1 212 555 0100.'}]}}
  r=validate(raw,docs);self.assertEqual(r['company_email'],'info@example.com')
  self.assertEqual(r['person_email'],'');self.assertEqual(r['person_phone'],'')
 def test_linkedin_must_be_returned_profile_and_named_person(self):
  docs=[{'id':'D1','url':'https://www.linkedin.com/in/jane-doe','text':'Jane Doe, Purchasing Director at Example'}]
  f=lambda value:{'value':value,'evidence':[{'doc_id':'D1','quote':docs[0]['text']}]}
  r=validate({'person_name':f('Jane Doe'),'person_title':f('Purchasing Director'),'person_linkedin':f(docs[0]['url'])},docs)
  self.assertEqual(r['person_linkedin'],docs[0]['url'])
  r=validate({'person_linkedin':f('https://linkedin.com/in/guessed')},docs)
  self.assertEqual(r['person_linkedin'],'')
