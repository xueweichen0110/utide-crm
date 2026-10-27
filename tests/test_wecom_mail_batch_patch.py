import tempfile
from pathlib import Path
import unittest
from scripts.patch_wecom_mail_batch import build_patch,MARKER

ROOT=Path(__file__).resolve().parents[1]


class PatchTests(unittest.TestCase):
    def test_routing_helper_is_installed_and_second_apply_is_noop(self):
        with tempfile.TemporaryDirectory() as folder:
            plugin=Path(folder)
            (plugin/'dist/src').mkdir(parents=True)
            (plugin/'package.json').write_text('{"name":"@wecom/wecom-openclaw-plugin","version":"2026.7.2"}')
            (plugin/'dist/src/monitor.js').write_text('import * as path from "path";\n    try {\n        await routeAndDispatchMessage({')
            helper=(ROOT/'openclaw-handoff/channel-ui/utide-mail-batch.mjs').read_bytes()
            plan=build_patch(plugin,helper)
            self.assertIn('dist/src/utide-bridge-routing.mjs',plan)
            self.assertIn(b"'./utide-bridge-routing.mjs'",plan['dist/src/utide-mail-batch.mjs'])
            for name,data in plan.items(): (plugin/name).write_bytes(data)
            self.assertEqual(build_patch(plugin,helper),{})
            with self.assertRaises(ValueError): build_patch(plugin,helper+b'\n')

    def test_verified_channel_shape_and_ui_patch_coexist(self):
        upstream=ROOT/'.private/wecom-ui-review/upstream'
        if not upstream.exists(): self.skipTest('Local verified channel fixture not installed')
        helper=(ROOT/'openclaw-handoff/channel-ui/utide-mail-batch.mjs').read_bytes()
        plan=build_patch(upstream,helper)
        self.assertIn(MARKER,plan['dist/src/monitor.js'].decode())
        self.assertIn('MediaPaths: undefined',plan['dist/src/monitor.js'].decode())
        with tempfile.TemporaryDirectory() as folder:
            plugin=Path(folder)
            (plugin/'dist/src').mkdir(parents=True)
            (plugin/'package.json').write_bytes((upstream/'package.json').read_bytes())
            for name,data in plan.items(): (plugin/name).write_bytes(data)
            self.assertEqual(build_patch(plugin,helper),{})
            with self.assertRaises(ValueError): build_patch(plugin,helper+b'\n')

    def test_unsupported_version_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)
            (path/'package.json').write_text('{"name":"@wecom/wecom-openclaw-plugin","version":"other"}')
            with self.assertRaises(ValueError): build_patch(path,b'')
