import json
import tempfile
import unittest
from pathlib import Path
from scripts.draft_live_diagnostic_apply import plan


class DiagnosticPackageTests(unittest.TestCase):
    def test_all_baselines_preflight_before_any_mutation(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'one.py').write_text('value=1\n')
            (root/'two.py').write_text('unexpected=1\n')
            patches=[dict(path='one.py',before='value=1',after='value=2'),
                     dict(path='two.py',before='value=1',after='value=2')]
            with self.assertRaises(ValueError):plan(root,patches)
            self.assertEqual((root/'one.py').read_text(),'value=1\n')

    def test_actual_release_patches_compile_and_preserve_unrelated_code(self):
        project=Path(__file__).resolve().parents[1]
        patches=json.loads((project/'outputs/draft-live-diagnostic-20261113-r1/patches.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name in {p['path'] for p in patches}:
                current=(project/name).read_text(encoding='utf-8-sig')
                for patch in reversed([p for p in patches if p['path']==name]):
                    self.assertEqual(current.count(patch['after']),1)
                    current=current.replace(patch['after'],patch['before'],1)
                target=root/name;target.parent.mkdir(parents=True,exist_ok=True)
                target.write_text(current+'\n# unrelated change preserved\n',encoding='utf-8')
            changes=plan(root,patches)
            self.assertEqual(len(changes),3)
            for target,source in changes.items():
                self.assertIn('# unrelated change preserved',source)
                target.write_text(source,encoding='utf-8')
            self.assertEqual(plan(root,patches),{})
