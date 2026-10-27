import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scripts import install_sales_update_skills as installer

class SalesSkillsTests(unittest.TestCase):
    def test_known_baseline_updates_but_unknown_customization_is_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);workspace=root/'workspace';package=root/'package'
            name='skills/utide-first-contact-email/SKILL.md'
            source=package/'openclaw-handoff/workspace/wecom-crm'/name
            target=workspace/name;source.parent.mkdir(parents=True);target.parent.mkdir(parents=True)
            source.write_bytes(b'new reviewed rules');target.write_bytes(b'old rules')
            digest=lambda data:hashlib.sha256(data).hexdigest()
            (package/'skills-manifest.json').write_text(json.dumps({name:{'after':digest(source.read_bytes()),'accepted':[digest(target.read_bytes())]}}))
            with patch.object(installer,'ROOT',package):
                self.assertEqual(installer.build_plan(workspace),{name:source.read_bytes()})
                self.assertEqual(target.read_bytes(),b'old rules')
                target.write_bytes(b'custom rules')
                with self.assertRaisesRegex(ValueError,'Unknown Skill'):installer.build_plan(workspace)
                self.assertEqual(target.read_bytes(),b'custom rules')

    def test_both_workspaces_are_checked_before_either_is_written(self):
        with patch.object(installer,'build_plan',side_effect=[{'x':b'new'},ValueError('unknown second workspace')]),\
             patch.object(installer,'apply_plan') as apply,\
             patch('sys.argv',['installer','--workspace','first','--workspace','second','--apply']):
            with self.assertRaises(ValueError):installer.main()
        apply.assert_not_called()
