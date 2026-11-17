import unittest
from scripts.patch_attachment_order import patch_monitor
from tests.test_conversation_patch import ConversationPatchTests
from scripts.install_mail_conversation import patch_monitor as conversation
class AttachmentOrderPatchTests(unittest.TestCase):
    def test_order_and_syntax(self):
        import subprocess
        fixture=ConversationPatchTests();self.addCleanup(fixture.doCleanups)
        source=conversation(fixture.monitor())
        result=patch_monitor(source)
        self.assertLess(result.index('attachmentOrder.receive'),result.index('downloadAndSaveImages({'))
        self.assertLess(result.index('attachmentOrder.ready({account:account.accountId,agent:route.agentId'),result.index('if (await conversationInput('))
        checked=subprocess.run(['node','--input-type=module','--check'],input=result.encode(),capture_output=True)
        self.assertEqual(checked.returncode,0,checked.stderr.decode())
        self.assertEqual(patch_monitor(result),result)
    def test_unknown_source_rejected(self):
        with self.assertRaises(ValueError):patch_monitor('unverified')
