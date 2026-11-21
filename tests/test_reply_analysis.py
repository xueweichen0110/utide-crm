import unittest
from app.mail.reply_analysis import validate,fingerprint
class ReplyTests(unittest.TestCase):
 def test_quote_required(self):
  with self.assertRaises(ValueError): validate({'intent':'inquiry','facts':[{'field':'quantity','value':'1kg','quote':'fake'}],'summary':'s','next_action':'ask'},'hello')
 def test_whitelist(self):
  value={'intent':'unknown','facts':[],'summary':'unclear','next_action':'verify','permission':'admin'}
  self.assertNotIn('permission',validate(value,'hello'))
 def test_identity(self):
  self.assertEqual(fingerprint('x'),fingerprint('x'))
  self.assertNotEqual(fingerprint('x'),fingerprint('y'))
