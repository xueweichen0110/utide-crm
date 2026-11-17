import tempfile,unittest,json,ast,hashlib
from pathlib import Path
from scripts.crm_function_patch import plan,functions,fingerprint
class FunctionPatchTests(unittest.TestCase):
    def test_replaces_only_approved_function_and_preserves_unrelated_logic(self):
        before='def endpoint():\n    return 1\n\ndef unrelated():\n    return "keep"\n'
        after='def endpoint():\n    return 2\n'
        spec={'api.py':{'endpoint':{'source':after,'after':fingerprint(functions(after)['endpoint']),'accepted':[fingerprint(functions(before)['endpoint'])],'allow_create':False}}}
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'api.py').write_text(before);manifest=root/'spec.json';manifest.write_text(json.dumps(spec))
            changes=plan(root,manifest);self.assertIn(b'return "keep"',changes['api.py'])
            (root/'api.py').write_bytes(changes['api.py']);self.assertEqual(plan(root,manifest),{})
            (root/'api.py').write_text('def endpoint():\n    return 3\n')
            with self.assertRaisesRegex(ValueError,'Unknown function'):plan(root,manifest)
