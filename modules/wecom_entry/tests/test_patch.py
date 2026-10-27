import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from scripts.patch_wecom_ui import build_patch as ui_patch
from scripts.patch_wecom_mail_batch import build_patch as batch_patch
from modules.wecom_entry.tools.patch_channel import build_patch, HELPER

ROOT=Path(__file__).resolve().parents[3]
ARCHIVE=ROOT/'.private/wecom-ui-review/official-2026.7.2.tgz'

class EntryPatchTests(unittest.TestCase):
    def test_installed_v1_only_needs_the_updated_entry_helper(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);self.fixture(root)
            helper=(ROOT/'modules/wecom_entry/runtime/entry.mjs').read_bytes()
            for name,data in build_patch(root,helper).items(): (root/name).write_bytes(data)
            with tarfile.open(ROOT/'dist/utide-wecom-entry-20261022-v1.tar.gz') as archive:
                old=archive.extractfile('utide-wecom-entry-20261022-v1/modules/wecom_entry/runtime/entry.mjs').read()
            (root/HELPER).write_bytes(old)
            update=build_patch(root,helper)
            self.assertEqual(set(update),{HELPER})
            self.assertEqual(update[HELPER],helper)

    def fixture(self,root):
        if not ARCHIVE.exists(): self.skipTest('Verified official plugin fixture unavailable')
        with tarfile.open(ARCHIVE) as archive:
            for name in ('package.json','dist/src/monitor.js','dist/src/dm-policy.js','dist/src/message-sender.js'):
                dest=root/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(archive.extractfile('package/'+name).read())
        for patch,args in [(ui_patch,[(ROOT/'openclaw-handoff/channel-ui/utide-wecom-ui.mjs').read_bytes()]),
                           (batch_patch,[(ROOT/'openclaw-handoff/channel-ui/utide-mail-batch.mjs').read_bytes()])]:
            for name,data in patch(root,*args).items(): (root/name).write_bytes(data)

    def test_weather_v2_entry_helper_can_upgrade_without_reinstalling_channel(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);self.fixture(root)
            helper=(ROOT/'modules/wecom_entry/runtime/entry.mjs').read_bytes()
            for name,data in build_patch(root,helper).items(): (root/name).write_bytes(data)
            with tarfile.open(ROOT/'dist/utide-wecom-entry-20261022-v2.tar.gz') as archive:
                old=archive.extractfile('utide-wecom-entry-20261022-v2/modules/wecom_entry/runtime/entry.mjs').read()
            (root/HELPER).write_bytes(old)
            self.assertEqual(set(build_patch(root,helper)),{HELPER})

    def test_native_pairing_order_idempotence_and_syntax(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);self.fixture(root)
            helper=(ROOT/'modules/wecom_entry/runtime/entry.mjs').read_bytes()
            plan=build_patch(root,helper)
            monitor=plan['dist/src/monitor.js'].decode()
            self.assertLess(monitor.index('if (!dmPolicyResult.allowed)'),monitor.index('classifyEntry({'))
            self.assertLess(monitor.index('classifyEntry({'),monitor.index('downloadAndSaveImages({'))
            self.assertIn('probeOnly',plan['dist/src/dm-policy.js'].decode())
            self.assertIn('attachmentIntake({',monitor)
            self.assertIn('onProgress:',monitor)
            self.assertNotIn('这是文件接收结果。',monitor)
            for name,data in plan.items():
                check=subprocess.run(['node','--input-type=module','--check'],input=data,capture_output=True)
                self.assertEqual(check.returncode,0,check.stderr.decode())
                (root/name).write_bytes(data)
            self.assertEqual(build_patch(root,helper),{})
            dispatch=subprocess.run(['node',str(ROOT/'modules/wecom_entry/tests/fixtures/dispatch.mjs'),str(root/'dist/src/monitor.js'),str(root/'dist/src/dm-policy.js')],capture_output=True)
            self.assertEqual(dispatch.returncode,0,dispatch.stderr.decode())
            with self.assertRaises(ValueError): build_patch(root,helper+b'// unknown')

    def test_requires_existing_batch_patch_and_known_channel(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);self.fixture(root)
            source=root/'dist/src/monitor.js'
            source.write_text(source.read_text(encoding='utf-8').replace('// UTIDE_MAIL_BATCH_V2','// removed'),encoding='utf-8')
            with self.assertRaises(ValueError): build_patch(root,b'')

    def test_previous_helpers_upgrade_without_overwriting_unknown_customizations(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);self.fixture(root)
            mail=root/'dist/src/utide-mail-batch.mjs'
            source=mail.read_text(encoding='utf-8')
            mail.write_text('\n'.join(line for line in source.split('\n') if 'const progress=async' not in line and 'await progress(' not in line),encoding='utf-8',newline='\n')
            helper=(ROOT/'modules/wecom_entry/runtime/entry.mjs').read_bytes()
            plan=build_patch(root,helper)
            self.assertIn('dist/src/utide-mail-batch.mjs',plan)
            mail.write_bytes(b'// unknown customization')
            with self.assertRaises(ValueError): build_patch(root,helper)
            (root/'package.json').write_text(json.dumps({'name':'other','version':'2026.7.2'}))
            with self.assertRaises(ValueError): build_patch(root,b'')

if __name__=='__main__': unittest.main()
