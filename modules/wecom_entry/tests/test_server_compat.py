"""Regression against the actual pre-v5 server channel, without secrets or config."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import tarfile
import unittest

from modules.wecom_entry.tools.patch_channel import build_patch, HELPER
from scripts.patch_wecom_ui import apply_plan

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = Path(__file__).parent / 'fixtures/server-20261024'


class ServerCompatibilityTests(unittest.TestCase):
    def test_deployed_acceptance_v1_entry_and_grant_upgrade_together(self):
        with tempfile.TemporaryDirectory() as folder:
            plugin=Path(folder)/'plugin';shutil.copytree(FIXTURE,plugin)
            helper=(ROOT/'modules/wecom_entry/runtime/entry.mjs').read_bytes()
            for name,data in build_patch(plugin,helper).items():(plugin/name).write_bytes(data)
            with tarfile.open(ROOT/'dist/utide-mail-acceptance-fix-20261024-v1.tar.gz') as archive:
                for source,target in [('entry.mjs',HELPER),('save-grant.mjs','dist/src/save-grant.mjs')]:
                    old=archive.extractfile('utide-mail-acceptance-fix-20261024-v1/modules/wecom_entry/runtime/'+source).read()
                    (plugin/target).write_bytes(old)
            update=build_patch(plugin,helper)
            self.assertEqual(set(update),{HELPER,'dist/src/save-grant.mjs'})

    def test_server_upgrade_preserves_progress_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as folder:
            plugin = Path(folder) / 'plugin'
            shutil.copytree(FIXTURE, plugin)
            helper = (ROOT / 'modules/wecom_entry/runtime/entry.mjs').read_bytes()
            original = (plugin / 'dist/src/monitor.js').read_text(encoding='utf-8')
            plan = build_patch(plugin, helper)
            monitor = plan['dist/src/monitor.js'].decode()
            self.assertIn('applyTaskContext(ctxPayload, intakeText);', monitor)
            self.assertIn('noteUserMessage({actor:', monitor)
            self.assertIn('bridgeConfig:config.plugins?', monitor)
            self.assertEqual(monitor.count('onProgress:'), original.count('onProgress:'))
            self.assertNotIn('dist/src/utide-wecom-ui.mjs', plan)
            self.assertNotIn('dist/src/dm-policy.js', plan)
            welcome = helper.decode().split('export async function handleWelcome()', 1)[1].split('\n}', 1)[0]
            self.assertNotIn('reply(', welcome)
            self.assertNotIn('checkAccess(', welcome)
            self.assertIn('dist/src/save-grant.mjs', plan)
            self.assertIn('dist/src/save-intent.mjs', plan)
            def check(data):
                subprocess.run(['node', '--input-type=module', '--check'],
                    input=data, capture_output=True, check=True, timeout=20)
            apply_plan(plugin, plan, Path(folder) / 'backup', check)
            self.assertEqual(build_patch(plugin, helper), {})
            self.assertEqual((Path(folder) / 'backup' / HELPER).read_bytes(),
                (FIXTURE / HELPER).read_bytes())

    def test_unknown_entry_still_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            plugin = Path(folder) / 'plugin'
            shutil.copytree(FIXTURE, plugin)
            entry = plugin / HELPER
            entry.write_bytes(entry.read_bytes() + b'\n// unknown local changes\n')
            with self.assertRaises(ValueError):
                build_patch(plugin, (ROOT / 'modules/wecom_entry/runtime/entry.mjs').read_bytes())
