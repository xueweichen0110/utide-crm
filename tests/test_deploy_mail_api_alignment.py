import unittest
from scripts.deploy_mail_api_alignment_20261118 import replace_image, assert_only_api_image


class AlignmentDeployTests(unittest.TestCase):
    def test_replaces_only_image_variable_and_keeps_secrets_send_and_comments(self):
        text='SECRET=keep\nUTIDE_MAIL_SEND_ENABLED=1\n# note\nUTIDE_PRODUCTION_API_IMAGE=old\n'
        new=replace_image(text,'sha256:'+'a'*64)
        self.assertIn('SECRET=keep\nUTIDE_MAIL_SEND_ENABLED=1\n# note\n',new)
        self.assertEqual(new.count('UTIDE_PRODUCTION_API_IMAGE='),1)

    def test_missing_or_duplicate_image_rejected(self):
        for text in ('', 'UTIDE_PRODUCTION_API_IMAGE=x\nUTIDE_PRODUCTION_API_IMAGE=y\n'):
            with self.assertRaises(AssertionError):replace_image(text,'sha256:'+'a'*64)

    def test_changes_beyond_image_rejected(self):
        before={'services':{'api':{'image':'old','environment':{'UTIDE_PRODUCTION_API_IMAGE':'old','SEND':'1'}},'idle':{'image':'idle'}}}
        after={'services':{'api':{'image':'new','environment':{'UTIDE_PRODUCTION_API_IMAGE':'new','SEND':'1'}},'idle':{'image':'idle'}}}
        assert_only_api_image(before,after,'new')
        after['services']['api']['environment']['SEND']='0'
        with self.assertRaises(AssertionError):assert_only_api_image(before,after,'new')


if __name__ == '__main__':unittest.main()
