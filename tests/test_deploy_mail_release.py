import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class ReleaseDeploymentTests(unittest.TestCase):
    def args(self,root,apply=False):
        return SimpleNamespace(release_dir=str(root),image_version='20261024-acceptance-v3',
            channel_dir=str(root/'channel'),state_root=str(root/'state'),project_root=str(root/'project'),
            backup_root=str(root/'backups'),apply=apply)

    def test_preview_never_installs_patches_or_restarts(self):
        from scripts import deploy_mail_release as deploy
        with tempfile.TemporaryDirectory() as folder:
            calls=[]
            with patch.object(deploy,'validate_release',return_value='0.1.8'),patch.object(deploy,'backup') as backup:
                deploy.execute(self.args(Path(folder)),lambda command,**kw:calls.append(command))
            backup.assert_not_called()
            self.assertTrue(calls)
            self.assertFalse(any('--apply' in c or 'restart' in c or 'install' in c or 'up' in c for c in calls))

    def test_preflight_failure_stops_before_any_mutation(self):
        from scripts import deploy_mail_release as deploy
        with tempfile.TemporaryDirectory() as folder:
            def fail(*args,**kwargs):raise RuntimeError('synthetic preflight failure')
            with patch.object(deploy,'validate_release',return_value='0.1.8'),patch.object(deploy,'backup') as backup:
                with self.assertRaises(RuntimeError):deploy.execute(self.args(Path(folder),True),fail)
            backup.assert_not_called()

    def test_cancelled_plugin_install_cannot_switch_backend_images(self):
        from scripts import deploy_mail_release as deploy
        with tempfile.TemporaryDirectory() as folder:
            calls=[]
            def runner(command,**kwargs):
                calls.append(command)
                return SimpleNamespace(stdout='0.1.7')
            with patch.object(deploy,'validate_release',return_value='0.1.8'),patch.object(deploy,'backup') as backup:
                with self.assertRaisesRegex(RuntimeError,'Plugin was not updated'):
                    deploy.execute(self.args(Path(folder),True),runner)
            backup.assert_called_once()
            self.assertFalse(any('up' in c or 'restart' in c for c in calls))
            self.assertFalse(any('scripts.prepare_mail_acceptance_fix' in c and '--apply' in c for c in calls))
