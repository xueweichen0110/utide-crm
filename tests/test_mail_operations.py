import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import mail_operations as ops
from scripts import install_mail_operations as installer


def config(environment='test'):
    db='utide_test' if environment=='test' else 'utide_crm'
    return {'name':'utide-mail-'+environment,'services':{
        name:{'image':'utide-mail-'+('api' if name=='api' else 'idle')+':20261024-v5-r1-'+environment,
              'environment':{'DB_NAME':db,'DB_PASSWORD':'private-value'}}
        for name in ('api','mail-idle')}}


class MailOperationsTests(unittest.TestCase):
    def test_failed_second_environment_preflight_changes_neither_wrapper(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with patch.object(installer,'preflight',side_effect=[None,ValueError('mismatch')]):
                with self.assertRaises(ValueError):installer.install(root,['test','production'],True,root/'backup')
            self.assertFalse(list(root.rglob('mail-stack.sh')))
            self.assertFalse((root/'backup').exists())

    def test_configuration_error_does_not_echo_raw_docker_output(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            locations=ops.paths(Path(folder),'test')
            for key in ('env','managed','images'):
                p=locations[key];p.parent.mkdir(parents=True,exist_ok=True);p.write_text('')
            with patch.object(ops.subprocess,'run',return_value=SimpleNamespace(returncode=1,
                stdout='private-value',stderr='secret-password')):
                with self.assertRaises(ValueError) as result:ops.load_config(locations,'test')
            self.assertNotIn('private-value',str(result.exception))
            self.assertNotIn('secret-password',str(result.exception))

    def test_commands_use_exact_current_files_and_restrict_actions(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            paths=ops.paths(root,'test')
            for p in (paths['env'],paths['managed'],paths['images']):
                p.parent.mkdir(parents=True,exist_ok=True);p.write_text('test')
            command=ops.compose_command(paths,'test')
            self.assertIn(str(paths['env']),command)
            self.assertEqual(command.count('-f'),2)
            self.assertEqual(ops.action_args('up','all',40),
                ['up','-d','--no-deps','--no-build','--pull','never','api','mail-idle'])
            with self.assertRaises(ValueError):ops.action_args('down','all',40)

    def test_wrong_database_and_partial_old_compose_rejected(self):
        ops.validate(config(),'test')
        bad=config();bad['services']['api']['environment']['DB_NAME']='utide_crm'
        with self.assertRaises(ValueError):ops.validate(bad,'test')
        bad=config();del bad['services']['mail-idle']
        with self.assertRaises(ValueError):ops.validate(bad,'test')
        bad=config();bad['services']['api']['image']='utide-mail-api:latest'
        with self.assertRaises(ValueError):ops.validate(bad,'test')

    def test_host_environment_cannot_override_file_values(self):
        with tempfile.TemporaryDirectory() as folder:
            env=Path(folder)/'.env';env.write_text("DB_PASSWORD='server'\nKIMI_API_KEY='key'\n")
            result=ops.compose_environment(env,{'DB_PASSWORD':'wrong','KIMI_API_KEY':'wrong',
                'PATH':'keep','COMPOSE_PROFILES':'unexpected'})
            self.assertNotIn('DB_PASSWORD',result)
            self.assertNotIn('KIMI_API_KEY',result)
            self.assertNotIn('COMPOSE_PROFILES',result)
            self.assertEqual(result['PATH'],'keep')

    def test_status_reports_selected_fields_without_secret_values(self):
        info={'Name':'/utide-mail-test-api-1','Config':{'Image':'image',
            'Env':['DB_NAME=utide_test','DB_PASSWORD=private-value','KIMI_API_KEY=private-key',
                'BROWSERLESS_URL=http://utide-browser:3000','BROWSERLESS_TOKEN=private-browser-token']},
            'State':{'Status':'running','Health':{'Status':'healthy'}},'RestartCount':0}
        text=json.dumps(ops.container_summary(info,'api',config(),'test'))
        self.assertNotIn('private-value',text);self.assertNotIn('private-key',text);self.assertNotIn('private-browser-token',text)
        self.assertIn('utide_test',text);self.assertIn('healthy',text)
        self.assertTrue(json.loads(text)['browserless_configuration']['token'])

    def test_preview_writes_nothing_and_apply_backs_up_wrapper(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);backup=root/'backups'
            directory=ops.paths(root,'test')['directory'];directory.mkdir(parents=True)
            old=directory/'mail-stack.sh';old.write_text('#!/bin/sh\n# old manager\n')
            with patch.object(installer,'preflight'),contextlib.redirect_stdout(io.StringIO()):
                installer.install(root,['test'],False,backup)
                self.assertIn('old manager',old.read_text())
                self.assertFalse(backup.exists())
                installer.install(root,['test'],True,backup)
                wrapper=old.read_bytes()
                installer.install(root,['test'],True,backup)
            self.assertEqual(old.read_bytes(),wrapper)
            self.assertIn('mail-stack-v5.py',wrapper.decode())
            saved=list(backup.rglob('mail-stack.sh'))
            self.assertTrue(any(b'old manager' in p.read_bytes() for p in saved))
