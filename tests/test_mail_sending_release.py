import hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from scripts.configure_mail_sending import updated_managed,updated_env

class SendingDeploymentTests(unittest.TestCase):
    def test_api_only_switch_preserves_networks_and_listener(self):
        original={'services':{'api':{'environment':{'DB_NAME':'utide_test'},'networks':{'bridge':{},'browserless':{}}},'mail-idle':{'environment':{'DB_NAME':'utide_test'}}}}
        result=updated_managed(original)
        self.assertEqual(result['services']['api']['environment']['UTIDE_MAIL_SEND_ENABLED'],'${UTIDE_MAIL_SEND_ENABLED}')
        self.assertEqual(result['services']['api']['networks'],original['services']['api']['networks'])
        self.assertEqual(result['services']['mail-idle'],original['services']['mail-idle'])
        self.assertNotIn('UTIDE_MAIL_SEND_ENABLED',original['services']['api']['environment'])
    def test_list_environment_and_duplicate_values(self):
        config={'services':{'api':{'environment':['DB_NAME=utide_test']},'mail-idle':{'environment':[]}}}
        self.assertIn('UTIDE_MAIL_SEND_ENABLED=${UTIDE_MAIL_SEND_ENABLED}',updated_managed(config)['services']['api']['environment'])
        with self.assertRaises(ValueError):updated_env('UTIDE_MAIL_SEND_ENABLED=0\nUTIDE_MAIL_SEND_ENABLED=1\n','0')
        self.assertEqual(updated_env('DB_PASSWORD=private\n','0'),'DB_PASSWORD=private\nUTIDE_MAIL_SEND_ENABLED=0\n')
        self.assertIn('UTIDE_MAIL_SEND_ENABLED=1',updated_env('UTIDE_MAIL_SEND_ENABLED=0\n','1'))

class SendingPackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts.build_mail_sending_release import payload
        cls.files=payload()
    def test_checksums_migrations_and_plugin_scope(self):
        import io,tarfile
        from scripts.build_mail_sending_release import digest
        for line in self.files['SHA256SUMS'].decode().splitlines():
            checksum,name=line.split('  ',1)
            self.assertEqual(hashlib.sha256(self.files[name]).hexdigest(),checksum,name)
        for environment,database in [('test','utide_test'),('production','utide_crm')]:
            text=self.files['sql/admin-'+environment+'.sql'].decode()
            self.assertIn("current_database()<>'"+database+"'",text)
            for version in ('025_mail_send_actions','026_mail_send_batches'):
                self.assertIn(digest(self.files['sql/'+version+'.sql']),text)
            self.assertNotIn('GRANT ALL',text)
        with tarfile.open(fileobj=io.BytesIO(self.files['utide-crm-tools-0.1.10.tgz'])) as tar:
            names=tar.getnames();self.assertIn('package/dist/index.js',names)
            self.assertFalse(any('.env' in name or '.private' in name for name in names))
    def test_backend_unknown_baseline_writes_nothing(self):
        import subprocess,sys
        from scripts.build_mail_sending_release import checked_archive
        company=checked_archive('utide-company-research-20261027-r1.tar.gz')
        v4=checked_archive('utide-mail-release-20261026-v5-r4.tar.gz')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);package=root/'package';target=root/'target'
            manifest=json.loads(self.files['backend-manifest.json'])
            for name in ('apply_backend.py','backend-manifest.json',*manifest):
                path=package/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(self.files[name])
            for name,entry in manifest.items():
                if entry['before'] is not None:
                    path=target/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(company.get(name,v4.get(name)))
            api=target/'app/api.py';api.write_bytes(b'unknown customized backend')
            result=subprocess.run([sys.executable,str(package/'apply_backend.py'),'--root',str(target),'--image-build'],capture_output=True)
            self.assertNotEqual(result.returncode,0)
            self.assertFalse((target/'app/mail/sending.py').exists())
            api.write_bytes(company['app/api.py'])
            result=subprocess.run([sys.executable,str(package/'apply_backend.py'),'--root',str(target),'--image-build'],capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)
            for name in manifest:self.assertEqual((target/name).read_bytes(),self.files[name])
    def test_channel_and_workspace_preserve_unmanaged_content(self):
        from scripts import install_mail_sending_channel as channel
        from scripts import install_mail_sending_workspace as workspace
        from scripts import install_sales_update_skills as skills
        from scripts.build_mail_sending_release import checked_archive
        company=checked_archive('utide-company-research-20261027-r1.tar.gz')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);package=root/'package';plugin=root/'plugin';work=root/'workspace'
            for name,data in self.files.items():
                path=package/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
            (plugin/'dist/src').mkdir(parents=True)
            (plugin/'package.json').write_text(json.dumps({'name':'@wecom/wecom-openclaw-plugin','version':'2026.7.2'}))
            (plugin/'dist/src/monitor.js').write_text('noteUserMessage attachmentIntake uiText')
            manifests=json.loads(self.files['channel-manifest.json'])
            for name in manifests:(plugin/name).write_bytes(self.files['channel-payload/'+name])
            with patch.object(channel,'ROOT',package):
                self.assertEqual(channel.build_plan(plugin),{})
                (plugin/'dist/src/save-intent.mjs').write_text('unknown custom helper')
                with self.assertRaises(ValueError):channel.build_plan(plugin)
            for name in json.loads(self.files['skills-manifest.json']):
                path=work/name;path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(company['openclaw-handoff/workspace/wecom-crm/'+name])
            fragment=self.files['AGENTS.fragment.md'].decode()
            (work/'AGENTS.md').write_text('Personal rules\n'+fragment+'\nFooter stays',encoding='utf-8')
            with patch.object(workspace,'ROOT',package),patch.object(skills,'ROOT',package):
                plan=workspace.build_plan(work)
                self.assertNotIn('AGENTS.md',plan)
                (work/'AGENTS.md').write_text('Personal rules\n'+fragment.replace('<!-- UTIDE_SALES_SCOPE_V2 -->','<!-- missing -->'),encoding='utf-8')
                with self.assertRaises(ValueError):workspace.build_plan(work)
