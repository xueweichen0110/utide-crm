import importlib.util
import json
import io
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('wecom_ui_patch', ROOT / 'scripts/patch_wecom_ui.py')
patcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patcher)
UPSTREAM = ROOT / '.private/wecom-ui-review/upstream'
HELPER = (ROOT / 'openclaw-handoff/channel-ui/utide-wecom-ui.mjs').read_bytes()


class WecomUiArguments(unittest.TestCase):
    def test_empty_plugin_argument_stops_before_path_resolution(self):
        error = io.StringIO()
        with patch('sys.argv', ['patch_wecom_ui.py', '--plugin-dir', '']), redirect_stderr(error):
            with self.assertRaises(SystemExit) as result:
                patcher.main()
        self.assertEqual(result.exception.code, 2)
        self.assertIn('插件目录为空', error.getvalue())


@unittest.skipUnless((UPSTREAM / 'dist/src/monitor.js').exists(), '需要已校验的官方2026.7.2样本')
class WecomUiPatch(unittest.TestCase):
    def make_plugin(self, parent):
        plugin = Path(parent) / 'plugin'
        (plugin / 'dist/src').mkdir(parents=True)
        for name in ('monitor.js', 'message-sender.js'):
            (plugin / 'dist/src' / name).write_bytes((UPSTREAM / 'dist/src' / name).read_bytes())
        (plugin / 'package.json').write_text(json.dumps({'name':'@wecom/wecom-openclaw-plugin', 'version':'2026.7.2'}), encoding='utf-8')
        return plugin

    def test_patch_preserves_native_cards_and_previous_partial_streaming(self):
        with tempfile.TemporaryDirectory() as temp:
            plugin = self.make_plugin(temp)
            monitor = plugin / 'dist/src/monitor.js'
            source = monitor.read_text(encoding='utf-8')
            source = source.replace('replyOptions: {', 'replyOptions: {\n                onPartialReply: async (payload) => { /* existing customization */ },', 1)
            monitor.write_text(source, encoding='utf-8')
            plan = patcher.build_patch(plugin, HELPER)
            changed = plan['dist/src/monitor.js'].decode()
            self.assertIn('existing customization', changed)
            self.assertIn('processTemplateCardsIfNeeded', changed)
            self.assertIn('await utideProgress.start()', changed)
            self.assertIn('onToolStart:', changed)
            self.assertIn('utideProgress.stop()', changed)
            self.assertEqual(monitor.read_text(encoding='utf-8'), source)
            self.assertEqual(plan['dist/src/utide-wecom-ui.mjs'], HELPER)

    def test_unknown_anchor_refuses_without_writing(self):
        with tempfile.TemporaryDirectory() as temp:
            plugin = self.make_plugin(temp)
            monitor = plugin / 'dist/src/monitor.js'
            source = monitor.read_text(encoding='utf-8').replace('replyOptions: {', 'renamedOptions: {')
            monitor.write_text(source, encoding='utf-8')
            with self.assertRaises(ValueError):
                patcher.build_patch(plugin, HELPER)
            self.assertEqual(monitor.read_text(encoding='utf-8'), source)

    def test_wrong_package_version_refuses(self):
        with tempfile.TemporaryDirectory() as temp:
            plugin = self.make_plugin(temp)
            (plugin / 'package.json').write_text(json.dumps({'name':'@wecom/wecom-openclaw-plugin', 'version':'other'}))
            with self.assertRaises(ValueError):
                patcher.build_patch(plugin, HELPER)

    def test_syntax_failure_precedes_backup_and_mutation(self):
        with tempfile.TemporaryDirectory() as temp:
            plugin = self.make_plugin(temp)
            plan = patcher.build_patch(plugin, HELPER)
            original = (plugin/'dist/src/monitor.js').read_bytes()
            backup = Path(temp)/'backup'
            def reject(source):
                raise ValueError('syntax rejected')
            with self.assertRaises(ValueError):
                patcher.apply_plan(plugin, plan, backup, reject)
            self.assertEqual((plugin/'dist/src/monitor.js').read_bytes(), original)
            self.assertFalse(backup.exists())

    def test_backup_is_complete_and_reapplication_is_noop(self):
        with tempfile.TemporaryDirectory() as temp:
            plugin = self.make_plugin(temp)
            original = (plugin/'dist/src/monitor.js').read_bytes()
            plan = patcher.build_patch(plugin, HELPER)
            backup = Path(temp)/'backup'
            patcher.apply_plan(plugin, plan, backup, lambda source: None)
            self.assertEqual((backup/'dist/src/monitor.js').read_bytes(), original)
            self.assertTrue((backup/'manifest.json').exists())
            self.assertEqual(patcher.build_patch(plugin, HELPER), {})

    def test_known_v1_upgrade_changes_only_helper_and_unknown_helper_refuses(self):
        from unittest.mock import patch
        import hashlib
        with tempfile.TemporaryDirectory() as temp:
            plugin=self.make_plugin(temp)
            patcher.apply_plan(plugin,patcher.build_patch(plugin,HELPER),Path(temp)/'first-backup',lambda source:None)
            monitor=(plugin/'dist/src/monitor.js').read_bytes()
            old=b'// synthetic previous helper'
            (plugin/patcher.HELPER_PATH).write_bytes(old)
            with self.assertRaises(ValueError):patcher.build_patch(plugin,HELPER)
            with patch.object(patcher,'V1_HELPER_SHA256',hashlib.sha256(old).hexdigest()):
                plan=patcher.build_patch(plugin,HELPER)
            self.assertEqual(plan,{patcher.HELPER_PATH:HELPER})
            self.assertEqual((plugin/'dist/src/monitor.js').read_bytes(),monitor)


if __name__ == '__main__':
    unittest.main()
