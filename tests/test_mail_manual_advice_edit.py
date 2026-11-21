import unittest
from app.mail.prospects import plan_preview,current_development_advice
class Tests(unittest.TestCase):
 def test_manual_override(self):
  r={'extended_data':{'manual_development_advice':{'text':'contact buyer'}},'score_snapshot':{'next_action':'old'}}
  self.assertEqual(current_development_advice(r),'contact buyer')
 def test_preview_no_change(self):
  r={'prospect_code':'p','extended_data':{'manual_development_advice':{'text':'contact buyer'}}}
  self.assertEqual(plan_preview('update','',[],{'development_advice':'contact buyer'},r)['state'],'no_change')
 def test_no_five_part_required(self):
  r={'prospect_code':'p','score_snapshot':{'next_action':'old'}}
  self.assertEqual(plan_preview('update','',[],{'development_advice':'contact buyer'},r)['changes'],{'development_advice':'contact buyer'})
 def test_empty_rejected(self):
  with self.assertRaises(ValueError):plan_preview('update','',[],{'development_advice':''},{'prospect_code':'p'})
