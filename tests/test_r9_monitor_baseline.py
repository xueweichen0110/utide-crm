import hashlib,json,subprocess,sys,tarfile,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from scripts import apply_r9_monitor_baseline as updater
from scripts import install_unified_channel as installer
from scripts.build_r9_monitor_baseline import payload,BEFORE,AFTER,ROOT
from scripts.build_mail_html_browserless_release import archive_files
from scripts.patch_attachment_order import patch_monitor

class R9MonitorBaselineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source=Path('C:/Users/sailo/Desktop/utide-r9-channel-review.tar.gz')
        if not source.is_file():raise unittest.SkipTest('Operator-supplied reviewed channel archive required')
        assert hashlib.sha256(source.read_bytes()).hexdigest()=='f13f6ae4c1e326e1f3b8ae378e8d1e338c9f653745c2961acf1f5a0ba4811f5a'
        with tarfile.open(source) as archive:
            cls.monitor=archive.extractfile('dist/src/monitor.js').read()
            cls.meta=archive.extractfile('package.json').read()

    def test_exact_monitor_patch_preserves_existing_partial_reply(self):
        updated=patch_monitor(self.monitor.decode()).encode()
        self.assertEqual(hashlib.sha256(self.monitor).hexdigest(),BEFORE)
        self.assertEqual(hashlib.sha256(updated).hexdigest(),AFTER)
        callback='onPartialReply: utideUi ? (payload) => utideProgress.partial(payload) : undefined,'
        self.assertIn(callback,self.monitor.decode());self.assertIn(callback,updated.decode())
        checked=subprocess.run(['node','--input-type=module','--check'],input=updated,capture_output=True)
        self.assertEqual(checked.returncode,0,checked.stderr.decode())
        self.assertEqual(patch_monitor(updated.decode()).encode(),updated)

    def test_patch_only_updates_metadata_and_live_preflight_is_idempotent(self):
        release=archive_files(ROOT/'outputs/utide-unified-20261031-r9.tar.gz')
        old=archive_files(ROOT/'outputs/utide-unified-20261031-r8.tar.gz')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);target=root/'release';patchdir=root/'patch';plugin=root/'channel'
            for dest,files in [(target,release),(patchdir,payload())]:
                for name,data in files.items():
                    path=dest/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
            with patch.object(updater,'BASE',patchdir):
                self.assertEqual(set(updater.plan(target)),{'monitor-baselines.json','SHA256SUMS'})
            result=subprocess.run([sys.executable,str(patchdir/'apply.py'),'--release-dir',str(target),'--apply','--backup-root',str(root/'backup')],capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr.decode())
            with patch.object(updater,'BASE',patchdir):self.assertEqual(updater.plan(target),{})
            self.assertEqual((target/'backend-manifest.json').read_bytes(),release['backend-manifest.json'])
            for line in (target/'SHA256SUMS').read_text().splitlines():
                digest,name=line.split('  ',1);self.assertEqual(hashlib.sha256((target/name).read_bytes()).hexdigest(),digest)
            for name,data in old.items():
                if name.startswith('channel-payload/'):
                    path=plugin/name.removeprefix('channel-payload/');path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
            (plugin/'package.json').write_bytes(self.meta)
            (plugin/'dist/src/monitor.js').write_bytes(self.monitor)
            with patch.object(installer,'ROOT',target):
                plan=installer.build_plan(plugin)
                self.assertIn('dist/src/monitor.js',plan)
                self.assertIn(b'onPartialReply: utideUi ?',plan['dist/src/monitor.js'])
                for name,data in plan.items():
                    path=plugin/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
                self.assertEqual(installer.build_plan(plugin),{})
                with (plugin/'dist/src/monitor.js').open('a') as stream:stream.write('\n// unreviewed change')
                with self.assertRaises(ValueError):installer.build_plan(plugin)

    def test_unrelated_release_edits_are_not_concealed(self):
        release=archive_files(ROOT/'outputs/utide-unified-20261031-r9.tar.gz')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);target=root/'release';patchdir=root/'patch'
            for dest,files in [(target,release),(patchdir,payload())]:
                for name,data in files.items():
                    path=dest/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
            (target/'backend-manifest.json').write_text('{}')
            with patch.object(updater,'BASE',patchdir),self.assertRaises(ValueError):updater.plan(target)
