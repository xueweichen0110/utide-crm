import json,tempfile,unittest
from pathlib import Path
from scripts.publish_crm_rules import plan,SKILL
from scripts.inspect_crm_rules_refresh import inspect

class RuleReleaseTests(unittest.TestCase):
    def test_preserves_existing_rules_and_publishes_idempotently(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'AGENTS.md').write_text('Existing company rule',encoding='utf-8')
            manifest,files=plan(root)
            self.assertIn(b'Existing company rule',files['AGENTS.md'])
            self.assertNotIn('MEMORY.md',files)
            for name,data in files.items():
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
            self.assertEqual(plan(root),(manifest,files))

    def test_read_only_inspector_does_not_return_credentials(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'package.json').write_text('{"version":"2026.9.5"}')
            (root/'config.json').write_text(json.dumps({'secret':'synthetic-secret','skills':{'load':{'watch':False}}}))
            result=inspect(root,root,root/'config.json','synthetic')
            self.assertFalse(result['skills_watch'])
            self.assertNotIn('synthetic-secret',json.dumps(result))
