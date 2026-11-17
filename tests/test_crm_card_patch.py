import unittest
from scripts.patch_crm_review_cards import patch_monitor
from scripts.install_mail_conversation import patch_monitor as conversation_patch
from tests import test_conversation_patch as fixtures

class CardPatchTests(unittest.TestCase):
    def test_existing_conversation_transport_is_upgraded_once(self):
        fixture=fixtures.ConversationPatchTests()
        try:source=conversation_patch(fixture.monitor())
        finally:fixture.doCleanups()
        result=patch_monitor(source)
        self.assertIn('send:createReviewSender(wsClient,frame,chatId)',result)
        self.assertIn('reviewSender:(chatId)=>createReviewSender',result)
        self.assertEqual(result,patch_monitor(result))
        import subprocess
        check=subprocess.run(['node','--input-type=module','--check'],input=result.encode(),capture_output=True)
        self.assertEqual(check.returncode,0,check.stderr.decode())
    def test_unknown_monitor_is_rejected(self):
        with self.assertRaises(ValueError):patch_monitor('unknown')

class EntryErrorsTests(unittest.TestCase):
    def test_stage_is_reported_without_payload_or_false_rollback_claim(self):
        from pathlib import Path
        from scripts.patch_crm_entry_errors import patch_monitor
        source=Path('outputs/crm-r12-reviewed-check/channel/dist/src/monitor.js').read_text(encoding='utf-8')
        result=patch_monitor(source)
        self.assertIn('stage=${utideEntryStage} type=${error?.name',result)
        self.assertNotIn('尚未进入业务对话',result)
        self.assertEqual(result,patch_monitor(result))
        import subprocess
        checked=subprocess.run(['node','--input-type=module','--check'],input=result.encode(),capture_output=True)
        self.assertEqual(checked.returncode,0,checked.stderr.decode())
