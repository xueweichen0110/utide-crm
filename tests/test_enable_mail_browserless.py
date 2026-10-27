import copy
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import enable_mail_browserless as installer
from scripts.enable_mail_browserless import updated_managed


class EnableMailBrowserlessTests(unittest.TestCase):
    def config(self):
        return {
            'name':'utide-mail-test',
            'services':{
                'api':{'environment':{'DB_NAME':'utide_test'},'networks':{'database':{},'bridge':{}}},
                'mail-idle':{'environment':{'DB_NAME':'utide_test'},'networks':{'database':{},'bridge':{}}},
            },
            'networks':{'database':{'name':'utide-dev_dev'},'bridge':{'name':'root_default'}},
        }

    def test_adds_browserless_only_to_api_without_resolving_secret(self):
        source=self.config();updated=updated_managed(source,'test')
        self.assertEqual(source,self.config())
        self.assertEqual(updated['services']['api']['environment']['BROWSERLESS_TOKEN'],'${BROWSERLESS_TOKEN}')
        self.assertEqual(updated['services']['api']['environment']['BROWSERLESS_URL'],'${BROWSERLESS_URL}')
        self.assertIn('browserless',updated['services']['api']['networks'])
        self.assertNotIn('browserless',updated['services']['mail-idle']['networks'])
        self.assertEqual(updated['networks']['browserless'],{'external':True,'name':'utide-browser-net'})

    def test_is_idempotent(self):
        once=updated_managed(self.config(),'test')
        self.assertEqual(updated_managed(once,'test'),once)

    def test_accepts_mail_idle_networks_as_compose_list(self):
        source=self.config()
        source['networks'].update({'net_0':{'name':'root_default'},'net_1':{'name':'utide-dev_dev'}})
        source['services']['api']['networks']={'bridge':{},'database':{}}
        source['services']['mail-idle']['networks']=['net_0','net_1']
        updated=updated_managed(source,'test')
        self.assertEqual(updated['services']['mail-idle']['networks'],['net_0','net_1'])
        self.assertIn('browserless',updated['services']['api']['networks'])
        self.assertEqual(updated['services']['api']['networks']['database'],{})

    def test_accepts_api_environment_and_networks_as_compose_lists(self):
        source=self.config()
        source['services']['api']['environment']=['DB_NAME=utide_test']
        source['services']['api']['networks']=['database','bridge']
        updated=updated_managed(source,'test')
        self.assertEqual(updated['services']['api']['environment'],[
            'DB_NAME=utide_test','BROWSERLESS_URL=${BROWSERLESS_URL}',
            'BROWSERLESS_TOKEN=${BROWSERLESS_TOKEN}'])
        self.assertEqual(updated['services']['api']['networks'],['database','bridge','browserless'])

    def test_adds_missing_sections_without_mutating_input(self):
        source={'name':'utide-mail-test','services':{'api':{},'mail-idle':{}},'networks':{}}
        updated=updated_managed(source,'test')
        self.assertEqual(source,{'name':'utide-mail-test','services':{'api':{},'mail-idle':{}},'networks':{}})
        self.assertIn('browserless',updated['services']['api']['networks'])

    def test_refuses_conflicting_or_unsupported_compose_shape(self):
        bad=self.config();bad['networks']['browserless']={'external':True,'name':'other-network'}
        with self.assertRaises(ValueError):updated_managed(bad,'test')
        bad=self.config();bad['services']['mail-idle']['environment']['BROWSERLESS_TOKEN']='${BROWSERLESS_TOKEN}'
        with self.assertRaises(ValueError):updated_managed(bad,'test')
        bad=self.config();bad['services']['mail-idle']['networks']=['database','browserless']
        with self.assertRaises(ValueError):updated_managed(bad,'test')
        bad=self.config();bad['services']['api']['environment']=['DB_NAME=utide_test','DB_NAME=other']
        with self.assertRaises(ValueError):updated_managed(bad,'test')
        with self.assertRaises(ValueError):updated_managed({'name':'utide-mail-test','services':[]},'test')

    def test_apply_uses_tempfile_and_os_replace_and_keeps_token_out_of_output(self):
        staging=Path(__file__).resolve().parents[1]/'.private/test-browserless-installer'
        staging.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=staging) as folder:
            root=Path(folder);managed=root/'compose.managed.json';images=root/'images.json';env=root/'.env'
            config=self.config();config['services']['mail-idle']['networks']=['net_0','net_1']
            managed.write_text(json.dumps(config),encoding='utf-8');images.write_text('{}',encoding='utf-8')
            env.write_text('BROWSERLESS_URL=http://utide-browser:3000\nBROWSERLESS_TOKEN=secret-test-value\n',encoding='utf-8')
            location={'managed':managed,'images':images,'env':env,'directory':root}
            backup=root/'backups';output=io.StringIO()
            args=['installer','--environment','test','--project-root',str(root),'--apply','--backup-root',str(backup)]
            with patch.object(installer,'paths',return_value=location), \
                 patch.object(installer,'check_browserless_service'), \
                 patch.object(installer,'validate_candidate') as validate_candidate, \
                 patch('sys.argv',args),contextlib.redirect_stdout(output):
                self.assertEqual(installer.main(),0)
            updated=json.loads(managed.read_text(encoding='utf-8'))
            self.assertIn('browserless',updated['services']['api']['networks'])
            self.assertEqual(updated['services']['mail-idle']['networks'],['net_0','net_1'])
            self.assertEqual(len(list(backup.rglob('compose.managed.json'))),1)
            self.assertTrue(validate_candidate.called)
            self.assertNotIn('secret-test-value',output.getvalue())


if __name__=='__main__':unittest.main()
