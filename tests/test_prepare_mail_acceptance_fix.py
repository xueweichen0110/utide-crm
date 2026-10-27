import contextlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from scripts import prepare_mail_acceptance_fix as prepare
from scripts.mail_operations import paths


class AcceptanceDeployTests(unittest.TestCase):
    def fixture(self,root):
        config=root/'openclaw.json'
        original={'models':{'private':'keep-value'},'plugins':{'entries':{'utide-crm-tools':{'config':{'accountRoutes':{'existing':'preserve'}}}}}}
        config.write_text(json.dumps(original))
        for env in ('test','production'):
            target=paths(root,env)['images'];target.parent.mkdir(parents=True)
            target.write_text(json.dumps({'services':{service:{'image':f'utide-mail-{kind}:20261024-v5-r1-{env}'}
                for service,kind in (('api','api'),('mail-idle','idle'))}}))
        return config,original

    def test_preview_and_apply_keep_model_and_routes_and_back_up_both_environments(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);config,original=self.fixture(root)
            args=['tool','--project-root',str(root),'--openclaw-config',str(config)]
            with patch.object(prepare,'load_config'),patch.object(prepare.subprocess,'run',return_value=SimpleNamespace(returncode=0)),contextlib.redirect_stdout(io.StringIO()) as output:
                with patch('sys.argv',args):prepare.main()
                self.assertEqual(json.loads(config.read_text()),original)
                with patch('sys.argv',args+['--apply','--backup-root',str(root/'backups')]):prepare.main()
            final=json.loads(config.read_text())
            self.assertEqual(final['models'],original['models'])
            self.assertEqual(final['plugins']['entries']['utide-crm-tools']['config']['accountRoutes'],{'existing':'preserve'})
            self.assertEqual(final['plugins']['entries']['utide-crm-tools']['config']['batchResearchGuardAgents'],['wecom-crm','wecom-crm-production'])
            self.assertEqual(len(list((root/'backups').rglob('compose.v5-r1.images.json'))),2)
            self.assertNotIn('keep-value',output.getvalue())
            for env in ('test','production'):
                self.assertIn('acceptance-v1-'+env,paths(root,env)['images'].read_text())

    def test_missing_image_stops_before_any_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);config,original=self.fixture(root)
            with patch.object(prepare,'load_config'),patch.object(prepare.subprocess,'run',return_value=SimpleNamespace(returncode=1)),patch('sys.argv',['tool','--project-root',str(root),'--openclaw-config',str(config),'--apply','--backup-root',str(root/'backups')]):
                with self.assertRaises(SystemExit):prepare.main()
            self.assertEqual(json.loads(config.read_text()),original)
            self.assertFalse((root/'backups').exists())

    def test_v3_updates_both_image_overrides_without_rewriting_existing_openclaw_config(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);config,original=self.fixture(root)
            original['plugins']['entries']['utide-crm-tools']['config']['batchResearchGuardAgents']=['wecom-crm','wecom-crm-production']
            config.write_text(json.dumps(original));before=config.read_bytes()
            for env in ('test','production'):
                target=paths(root,env)['images']
                target.write_text(target.read_text().replace('20261024-v5-r1','20261024-acceptance-v1'))
            args=['tool','--project-root',str(root),'--openclaw-config',str(config),
                  '--image-version','20261024-acceptance-v3','--apply','--backup-root',str(root/'backups')]
            with patch.object(prepare,'load_config'),patch.object(prepare.subprocess,'run',return_value=SimpleNamespace(returncode=0)),patch('sys.argv',args),contextlib.redirect_stdout(io.StringIO()):prepare.main()
            self.assertEqual(config.read_bytes(),before)
            for env in ('test','production'):
                self.assertIn('acceptance-v3-'+env,paths(root,env)['images'].read_text())

    def test_html_browserless_can_select_test_only_from_html_draft(self):
        staging=Path(__file__).resolve().parents[1]/'.private/test-prepare-browserless'
        staging.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=staging) as folder:
            root=Path(folder);config,original=self.fixture(root)
            config.write_text(json.dumps({'plugins':{'entries':{'utide-crm-tools':{'config':{
                'batchResearchGuardAgents':['wecom-crm','wecom-crm-production']}}}}}))
            before_production=paths(root,'production')['images'].read_bytes()
            test_images=paths(root,'test')['images']
            test_images.write_text(json.dumps({'services':{
                'api':{'image':'utide-mail-api:20261026-html-draft-r1-test'},
                'mail-idle':{'image':'utide-mail-idle:20261026-html-draft-r1-test'}}}))
            args=['tool','--project-root',str(root),'--openclaw-config',str(root/'must-not-read-openclaw.json'),
                  '--image-version','20261026-html-browserless-r3','--environment','test']
            with patch.object(prepare,'load_config'),patch.object(prepare.subprocess,'run',return_value=SimpleNamespace(returncode=0)),contextlib.redirect_stdout(io.StringIO()):
                with patch('sys.argv',args):prepare.main()
                self.assertEqual(paths(root,'production')['images'].read_bytes(),before_production)
                with patch('sys.argv',args+['--apply','--backup-root',str(root/'backups')]):prepare.main()
            self.assertIn('20261026-html-browserless-r3-test',test_images.read_text())
            self.assertEqual(paths(root,'production')['images'].read_bytes(),before_production)
            self.assertFalse((root/'must-not-read-openclaw.json').exists())
