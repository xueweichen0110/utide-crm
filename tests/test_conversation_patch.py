import tempfile
import unittest
from pathlib import Path
from scripts.install_mail_conversation import patch_monitor

ROOT=Path(__file__).resolve().parents[1]

class ConversationPatchTests(unittest.TestCase):
    def monitor(self):
        # Exercise the actual previous entry patch on the captured official channel.
        from modules.wecom_entry.tools.patch_channel import build_patch
        import shutil,json
        from scripts.patch_wecom_ui import build_patch as ui_patch
        from scripts.patch_wecom_mail_batch import build_patch as batch_patch
        # Reuse the project test fixture construction, which verifies each prerequisite.
        from modules.wecom_entry.tests.test_patch import EntryPatchTests
        fixture=EntryPatchTests()
        folder=Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree,folder)
        fixture.fixture(folder)
        plan=build_patch(folder,(ROOT/'modules/wecom_entry/runtime/entry.mjs').read_bytes())
        return plan['dist/src/monitor.js'].decode()
    def test_patch_is_idempotent_and_preserves_dispatch_and_queue(self):
        text=self.monitor()
        result=patch_monitor(text)
        self.assertIn('conversationInput',result)
        self.assertIn('conversationFinished',result)
        self.assertIn('utideExpectedSession:row.session',result)
        self.assertIn('enqueueWeComChatTask',result)
        self.assertIn('if (state.utideDispatchSucceeded && isEntryTurn',result)
        self.assertIn('state.utideDispatchFailed=true;',result)
        import subprocess
        checked=subprocess.run(['node','--input-type=module','--check'],input=result.encode(),capture_output=True)
        self.assertEqual(checked.returncode,0,checked.stderr.decode())
        with tempfile.TemporaryDirectory() as folder:
            monitor=Path(folder)/'monitor.mjs';monitor.write_text(result,encoding='utf-8')
            dispatched=subprocess.run(['node',str(ROOT/'tests/fixtures/conversation-dispatch.mjs'),str(monitor)],capture_output=True)
            self.assertEqual(dispatched.returncode,0,dispatched.stderr.decode())
        self.assertEqual(patch_monitor(result),result)
    def test_unknown_monitor_is_rejected(self):
        with self.assertRaises(ValueError):patch_monitor('custom monitor')
