import unittest
from scripts.enable_test_mail_send import updated


class SwitchTests(unittest.TestCase):
    def test_only_api_switch_changes(self):
        original={'services':{'api':{'environment':{'DB_NAME':'utide_test','OTHER':'keep'}},'mail-idle':{'environment':{'DB_NAME':'utide_test'}}},'networks':{'keep':{}}}
        result=updated(original)
        self.assertNotIn('UTIDE_MAIL_SEND_ENABLED',original['services']['api']['environment'])
        self.assertEqual(result['services']['api']['environment']['UTIDE_MAIL_SEND_ENABLED'],'1')
        self.assertEqual(result['services']['mail-idle'],original['services']['mail-idle'])
        self.assertEqual(result['networks'],original['networks'])

    def test_list_environment_and_idempotence(self):
        config={'services':{'api':{'environment':['DB_NAME=utide_test','UTIDE_MAIL_SEND_ENABLED=0']},'mail-idle':{}}}
        result=updated(config)
        self.assertEqual(result['services']['api']['environment'],['DB_NAME=utide_test','UTIDE_MAIL_SEND_ENABLED=1'])
        self.assertEqual(updated(result),result)

    def test_duplicate_flag_rejected(self):
        with self.assertRaises(ValueError):updated({'services':{'api':{'environment':['UTIDE_MAIL_SEND_ENABLED=0','UTIDE_MAIL_SEND_ENABLED=1']}}})
