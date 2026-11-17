import json,unittest
from app.mail.pilot import build_message
from scripts.diagnose_mail_draft_lookup import probe
class LookupDiagnosticTests(unittest.TestCase):
 def test_empty_candidate_is_reported_without_hiding_other_candidate(self):
  old={'id':'11111111-1111-4111-8111-111111111111','mailbox':'own@example.test','payload':{'to':'client@example.test','subject':'private subject','body':'private body'}}
  raw=build_message(old['mailbox'],old['id'],old['payload']).as_bytes()
  class Box:
   def uid(self,command,*args):
    if command=='SEARCH':return 'OK',[b'1 2']
    return ('OK',[b')']) if args[0]==b'1' else ('OK',[(b'2',raw)])
  result=probe(Box(),old)
  self.assertTrue(result['candidates'][0]['empty'])
  self.assertTrue(result['candidates'][1]['identity_matches'])
  for secret in ('private subject','private body','client@example.test','own@example.test'):self.assertNotIn(secret,json.dumps(result))
