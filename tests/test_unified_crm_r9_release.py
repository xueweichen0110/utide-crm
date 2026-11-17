"""Verify r9 payload, old baseline retention and runtime channel imports offline."""
import hashlib,io,json,subprocess,sys,tarfile,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from scripts.build_unified_20261031_r9 import payload,baselines,digest,ROOT
from scripts import install_unified_channel as installer
from scripts import install_mail_conversation_workspace as workspace_installer
from scripts.build_mail_html_browserless_release import archive_files

class UnifiedCRMReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files=payload()
        cls.old=archive_files(ROOT/'outputs/utide-unified-20261031-r8.tar.gz')

    def test_backend_scope_preserves_deployed_mail(self):
        manifest=json.loads(self.files['backend-manifest.json'])
        self.assertTrue('app/api.py' in manifest)
        self.assertTrue(any(name.startswith('app/crm/') for name in manifest))
        self.assertFalse(any(name.startswith('app/mail/') for name in manifest))
        self.assertFalse(any(name.startswith('app/mail/') for name in self.files))

    def test_channel_and_plugin_paging_copies_are_identical(self):
        with tarfile.open(fileobj=io.BytesIO(self.files['utide-crm-tools-0.1.13.tgz'])) as archive:
            self.assertEqual(archive.extractfile('package/conversation.mjs').read(),self.files['channel-payload/dist/src/conversation.mjs'])
            for name in ('package/crm-review.mjs','package/dist/index.js'):self.assertIsNotNone(archive.getmember(name))
        channel=json.loads(self.files['unified-channel-manifest.json'])
        old=self.old['channel-payload/dist/src/conversation.mjs']
        self.assertIn(digest(old),channel['dist/src/conversation.mjs']['accepted'])
        self.assertIn(b'pageText',self.files['channel-payload/dist/src/conversation.mjs'])

    def test_known_monitor_preflight_and_runtime_import(self):
        from tests.test_conversation_patch import ConversationPatchTests
        from scripts.install_mail_conversation import patch_monitor
        fixture=ConversationPatchTests();self.addCleanup(fixture.doCleanups)
        monitor=patch_monitor(fixture.monitor()).replace('batchId:mailBatch?.batch_id || null','batchId:mailBatch?.batch_id || mailBatch?.file_id || null')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);release=root/'release';plugin=root/'channel'
            for name,data in self.files.items():
                if name.startswith(('channel-payload/','scripts/')) or name in ('unified-channel-manifest.json','monitor-baselines.json'):
                    target=release/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
            for name,data in self.old.items():
                if name.startswith('channel-payload/'):
                    target=plugin/name.removeprefix('channel-payload/');target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
            (plugin/'package.json').write_text('{"name":"@wecom/wecom-openclaw-plugin","version":"2026.7.2","type":"module"}')
            (plugin/'dist/src/monitor.js').write_text(monitor,encoding='utf-8')
            with patch.object(installer,'ROOT',release):
                plan=installer.build_plan(plugin)
                for name,data in plan.items():
                    target=plugin/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
                self.assertEqual(installer.build_plan(plugin),{})
                result=subprocess.run(['node','--input-type=module','-e',"await import(process.argv[1]);",(plugin/'dist/src/utide-conversation-channel.mjs').as_uri()],capture_output=True)
                self.assertEqual(result.returncode,0,result.stderr.decode())
                with (plugin/'dist/src/monitor.js').open('a') as stream:stream.write('\n// unknown customization\n')
                with self.assertRaises(ValueError):installer.build_plan(plugin)

    def test_crm_skill_can_be_created_without_replacing_mail_rules(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);release=root/'release';workspace=root/'workspace';workspace.mkdir()
            manifest=self.files['workspace-manifest.json'];data=json.loads(manifest)
            for name,item in data.items():
                target=release/item['source'];target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(self.files[item['source']])
            (release/'workspace-manifest.json').write_bytes(manifest)
            (workspace/'AGENTS.md').write_text('existing company rules',encoding='utf-8')
            with patch.object(workspace_installer,'ROOT',release):changes=workspace_installer.build_plan(workspace)
            self.assertEqual(list(changes),['skills/utide-lead-customer-management/SKILL.md'])
            self.assertEqual((workspace/'AGENTS.md').read_text(),'existing company rules')
    def test_backend_apply_preserves_r2_mail_sources(self):
        mail=archive_files(ROOT/'outputs/utide-mail-draft-replace-20261102-r2.tar.gz')
        manifest=json.loads(self.files['backend-manifest.json'])
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);release=root/'release';target=root/'app-root';target.mkdir()
            for name,data in self.files.items():
                if name in manifest or name in ('backend-manifest.json','apply_backend.py'):
                    path=release/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
            for name,entry in manifest.items():
                old=self.old.get(name)
                if old is None and entry['before'] is not None:
                    result=subprocess.run(['git','show','HEAD:'+name],cwd=ROOT,capture_output=True,check=True)
                    old=result.stdout
                if old is not None:
                    path=target/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(old)
            expected={}
            for name in ('app/mail/pilot.py','app/mail/sending.py','app/mail/sending_batch.py','app/mail/draft_recovery.py'):
                data=mail[name];path=target/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data);expected[name]=data
            result=subprocess.run([sys.executable,str(release/'apply_backend.py'),'--root',str(target),'--image-build'],capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr.decode()+result.stdout.decode())
            for name,data in expected.items():self.assertEqual((target/name).read_bytes(),data)
