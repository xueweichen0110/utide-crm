"""Candidate package integrity and reversible channel installation on a synthetic baseline."""
import hashlib,json,tempfile,unittest
from pathlib import Path
from scripts import build_crm_r12_release as release
from scripts import install_crm_r12_channel as installer
from scripts.build_mail_html_browserless_release import archive_files
from scripts.install_mail_conversation import patch_monitor as conversation_patch
from tests import test_conversation_patch as fixtures

class R12ReleaseTests(unittest.TestCase):
    def test_package_and_channel_install_are_complete_and_idempotent(self):
        files=release.payload()
        for line in files['SHA256SUMS'].decode().splitlines():
            expected,name=line.split('  ',1)
            self.assertEqual(hashlib.sha256(files[name]).hexdigest(),expected,name)
        baseline=archive_files(release.ROOT/'outputs/utide-unified-20261031-r10-1.tar.gz')
        fixture=fixtures.ConversationPatchTests()
        try:monitor=conversation_patch(fixture.monitor()).replace('batchId:mailBatch?.batch_id || null','batchId:mailBatch?.batch_id || mailBatch?.file_id || null')
        finally:fixture.doCleanups()
        original=installer.ROOT
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'release';plugin=Path(temp)/'channel';root.mkdir();plugin.mkdir()
            for name,data in files.items():
                dest=root/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
            (plugin/'package.json').write_text(json.dumps({'name':'@wecom/wecom-openclaw-plugin','version':'2026.7.2'}))
            target=plugin/'dist/src/monitor.js';target.parent.mkdir(parents=True);target.write_bytes(monitor.encode())
            helpers=json.loads(files['channel-release-manifest.json'])['helpers']
            for name,item in helpers.items():
                if not item['allow_create']:
                    dest=plugin/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(baseline['channel-payload/'+name])
            installer.ROOT=root
            try:
                plan=installer.build_plan(plugin)
                self.assertIn('dist/src/review-card.mjs',plan)
                for name,data in plan.items():(plugin/name).write_bytes(data)
                self.assertEqual(installer.build_plan(plugin),{})
            finally:installer.ROOT=original
            # Test the same unified source installer against the reported backend
            # baseline, retaining unrelated API code and proving repeat apply is empty.
            from scripts import apply_crm_unified_backend as backend_installer
            production=archive_files(release.ROOT/'outputs/utide-unified-20261031-r9.tar.gz')
            server=Path(temp)/'server';server.mkdir()
            for name,item in json.loads(files['backend-release-manifest.json']).items():
                if item['allow_create']:continue
                if name in production:data=production[name]
                elif name=='deploy/mail-idle/Dockerfile':
                    data=b'\n'.join(line for line in files['backend/'+name].split(b'\n') if not any(line.startswith(('COPY '+n+' ').encode()) for n in ('app/mail/sales_intake.py','app/mail/engagement.py','app/leads/store.py','scripts/run_mail_sales_intake.py')))
                else:self.fail('missing fixture '+name)
                dest=server/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
            for name in json.loads(files['backend-function-patches.json']):
                if name in production:source=production[name].decode()
                else:
                    source=(release.ROOT/name).read_text(encoding='utf-8')
                    if name.endswith('idle.py'):
                        a=source.index('                try:\n                    from app.mail.sales_intake import sync_sales_mail')
                        b=source.index('                try:\n                    from app.mail.cleanup import CleanupRepository',a)
                        source=source[:a]+source[b:]
                    else:
                        source=source.replace("def business(row):return not excluded(row)","def business(row):return metadata(row).get('mail_classification') not in EXCLUDED")
                        source=source.replace("if not excluded(row)}","if metadata(row).get('mail_classification') not in EXCLUDED}")
                        source='\n'.join(line for line in source.splitlines() if not line.startswith('def excluded('))+'\n'
                source+='\ndef untouched_release_sentinel():\n    return 123\n'
                dest=server/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(source.encode())
            prior=backend_installer.ROOT;backend_installer.ROOT=root
            try:
                changes=backend_installer.plan(server)
                self.assertNotIn('backend/app/api.py',changes)
                self.assertIn(b'untouched_release_sentinel',changes['app/api.py'])
                for name,data in changes.items():
                    dest=server/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
                self.assertEqual(backend_installer.plan(server),{})
            finally:backend_installer.ROOT=prior
