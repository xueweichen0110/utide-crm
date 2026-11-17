import tempfile,unittest,subprocess
from pathlib import Path

class SendChannelPackageTests(unittest.TestCase):
    def test_all_send_dependencies_are_packaged_and_importable(self):
        from scripts.crm_channel_payload import channel_payload
        payload=channel_payload()
        expected={'utide-entry.mjs','save-intent.mjs','mail-review.mjs','save-grant.mjs','conversation.mjs','utide-conversation-channel.mjs'}
        self.assertTrue(expected.issubset({Path(name).name for name in payload}))
        with tempfile.TemporaryDirectory() as temp:
            for name,data in payload.items():
                target=Path(temp)/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
                self.assertNotIn(b'../../../utide-crm-tools/',data)
            base=Path(temp)/'dist/src'
            js="Promise.all("+repr([(base/name).as_uri() for name in sorted(expected)]).replace("'",'"')+".map(path=>import(path))).then(()=>console.log('SEND_CHANNEL_IMPORT_GRAPH_OK')).catch(error=>{console.error(error);process.exit(1)})"
            result=subprocess.run(['node','--input-type=module','-e',js],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
