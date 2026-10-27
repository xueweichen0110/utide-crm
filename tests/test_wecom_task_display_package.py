import contextlib
import hashlib
import io
import json
from pathlib import Path
import runpy
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from scripts.build_wecom_task_display_fix import ROOT,payload

class TaskDisplayPackageTests(unittest.TestCase):
    def test_package_checksums_and_guarded_apply(self):
        files=payload()
        for line in files['SHA256SUMS'].decode().splitlines():
            expected,name=line.split('  ',1)
            self.assertEqual(hashlib.sha256(files[name]).hexdigest(),expected)
        staging=ROOT/'.private/task-display-package-test';staging.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=staging) as folder:
            root=Path(folder);package=root/'package';plugin=root/'plugin'
            for name,data in files.items():
                path=package/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
            (plugin/'dist/src').mkdir(parents=True)
            (plugin/'package.json').write_text(json.dumps({'name':'@wecom/wecom-openclaw-plugin','version':'2026.7.2'}))
            (plugin/'dist/src/save-grant.mjs').write_text('export function hasPendingMerge() {}')
            (plugin/'dist/src/monitor.js').write_text('attachmentIntake noteUserMessage uiText')
            with tarfile.open(ROOT/'dist/utide-mail-release-20261026-v5-r4.tar.gz') as tar:
                for member in tar.getmembers():
                    relative=member.name.split('/',1)[-1]
                    for source,target in [('modules/wecom_entry/runtime/entry.mjs','utide-entry.mjs'),
                        ('openclaw-handoff/channel-ui/utide-wecom-ui.mjs','utide-wecom-ui.mjs')]:
                        if relative==source:(plugin/'dist/src'/target).write_bytes(tar.extractfile(member).read())
            before={name:(plugin/name).read_bytes() for name in json.loads(files['manifest.json'])}
            command=['install','--plugin-dir',str(plugin),'--backup-root',str(root/'backup')]
            def run(arguments):
                with patch('sys.argv',arguments),patch('subprocess.run'),contextlib.redirect_stdout(io.StringIO()):
                    runpy.run_path(str(package/'install.py'),run_name='__main__')
            run(command)
            self.assertEqual({name:(plugin/name).read_bytes() for name in before},before)
            target=plugin/'dist/src/utide-entry.mjs';target.write_bytes(b'unknown custom helper')
            with self.assertRaises(SystemExit):run(command+['--apply'])
            self.assertEqual((plugin/'dist/src/utide-wecom-ui.mjs').read_bytes(),before['dist/src/utide-wecom-ui.mjs'])
            target.write_bytes(before['dist/src/utide-entry.mjs'])
            run(command+['--apply'])
            for name in before:self.assertEqual((plugin/name).read_bytes(),files['payload/'+name])
            self.assertEqual(len(list((root/'backup').rglob('utide-entry.mjs'))),1)
