"""Synthetic dual-environment preparation; no Docker or database access."""
import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
from scripts import prepare_mail_stack


class PrepareStackTests(unittest.TestCase):
    def test_test_stack_has_one_settings_source_and_fresh_listener_definition(self):
        with TemporaryDirectory() as folder:
            root=Path(folder);source=root/'original.json';source.write_text('{}')
            env_file=root/'.env.mail-test';env_file.write_text('')
            target=root/'managed'
            accounts={'a':{'address':'a@example.test','password_env':'A_PASSWORD'}}
            info={'Config':{'Image':'api:old','Env':['DB_NAME=utide_test','UTIDE_MAIL_PILOT_USERS=a'],
                  'Labels':{'com.docker.compose.project':'utide-mail-test','com.docker.compose.service':'api',
                    'com.docker.compose.project.working_dir':str(root),
                    'com.docker.compose.project.config_files':str(source)}},
                  'Mounts':[{'Destination':'/app/.private','Type':'volume','Name':'test-private','RW':True}],
                  'NetworkSettings':{'Networks':{'test-net':{}}}}
            def docker(command,**kwargs):
                if command[1]=='inspect':
                    if command[2]=='utide-mail-production-api-1':
                        return json.dumps([{'Mounts':[{'Destination':'/app/.private','Name':'production-private'}]}])
                    return json.dumps([info])
                if command[1]=='exec': return json.dumps(accounts)
                return json.dumps({'name':'utide-mail-test','services':{
                    'api':{'image':'api:new','environment':{'DB_NAME':'utide_test','UTIDE_MAIL_PILOT_USERS':'old'}},
                    'mail-idle':{'ports':['must-not-survive'],'profiles':['idle'],'environment':{'DB_NAME':'utide_test'}}}})
            argv=['prepare','--environment','test','--api-image','api:new','--idle-image','idle:new',
                  '--env-file',str(env_file),'--output-dir',str(target)]
            with patch('sys.argv',argv),patch.object(prepare_mail_stack,'management_script'), \
                 patch.object(prepare_mail_stack.subprocess,'check_output',side_effect=docker),contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(prepare_mail_stack.main(),0)
            settings=json.loads((target/'mail-settings.json').read_text())
            base=json.loads((target/'compose.base.json').read_text())
            self.assertEqual(settings['users'],['a'])
            self.assertEqual(settings['setup_mode'],'admin')
            self.assertNotIn('ports',base['services']['mail-idle'])
            self.assertNotIn('profiles',base['services']['mail-idle'])
            self.assertFalse((target/'bootstrap.json').exists())
            for service in ('api','mail-idle'):
                self.assertNotIn('UTIDE_MAIL_PILOT_USERS',base['services'][service]['environment'])
            self.assertTrue((target/'mail-stack.sh').exists())

    def test_shared_private_volume_between_test_and_production_is_rejected(self):
        info={'Mounts':[{'Destination':'/app/.private','Name':'same-private'}]}
        with self.assertRaisesRegex(ValueError,'不可共用'):
            prepare_mail_stack.verify_separate_private_storage(info,info)


if __name__=='__main__': unittest.main()
