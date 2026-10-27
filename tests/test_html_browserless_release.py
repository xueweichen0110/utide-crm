import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.build_mail_html_browserless_release import BASE_ARCHIVE, ROOT, archive_files, payload


class HtmlBrowserlessReleaseTests(unittest.TestCase):
    def test_release_layers_browserless_on_html_without_reverting_skills(self):
        files=payload()
        self.assertNotIn('app/mail/pilot.py',files)
        for skill in ('utide-first-contact-email','utide-inquiry-reply','utide-company-research'):
            name=f'openclaw-handoff/workspace/wecom-crm/skills/{skill}/SKILL.md'
            self.assertEqual(files[name],(ROOT/name).read_bytes())
        manifest=json.loads(files['backend-manifest.json'])
        self.assertTrue(manifest)
        self.assertTrue(all(name.startswith('modules/iqs_search/') for name in manifest))
        self.assertIn('modules/iqs_search/browserless.mjs',manifest)
        self.assertIn('scripts/enable_mail_browserless.py',files)
        self.assertIn('20261026-html-browserless-r3',files['scripts/prepare_mail_acceptance_fix.py'].decode())
        for line in files['SHA256SUMS'].decode().splitlines():
            expected,name=line.split('  ',1)
            self.assertEqual(hashlib.sha256(files[name]).hexdigest(),expected)

    def test_backend_overlay_accepts_known_r1_and_r4_baselines_and_rejects_unknown_module(self):
        files=payload()
        staging=ROOT/'.private/html-browserless-package-tests';staging.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=staging) as folder:
            root=Path(folder);package=root/'package'
            for name,data in files.items():
                target=package/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
            manifest=json.loads(files['backend-manifest.json'])
            for version,archive in (('r1',ROOT/'dist/utide-mail-release-20261024-v5-r1.tar.gz'),('r4',BASE_ARCHIVE)):
                app=root/version;old=archive_files(archive)
                for name,entry in manifest.items():
                    if entry['before'] is None:continue
                    target=app/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(old[name])
                html_pilot=app/'app/mail/pilot.py';html_pilot.parent.mkdir(parents=True);html_pilot.write_bytes(b'HTML draft source stays intact')
                apply=[sys.executable,str(package/'apply_backend.py'),'--root',str(app),'--image-build']
                result=subprocess.run(apply,capture_output=True,timeout=15)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                self.assertEqual(html_pilot.read_bytes(),b'HTML draft source stays intact')
                self.assertFalse((app/'app/mail/research.py').exists())
                for name,entry in manifest.items():self.assertEqual(hashlib.sha256((app/name).read_bytes()).hexdigest(),entry['after'])
            app=root/'unknown';old=archive_files(BASE_ARCHIVE)
            for name,entry in manifest.items():
                if entry['before'] is None:continue
                target=app/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(old[name])
            apply=[sys.executable,str(package/'apply_backend.py'),'--root',str(app),'--image-build']
            result=subprocess.run(apply,capture_output=True,timeout=15)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            conflict=app/'modules/iqs_search/fetch.mjs';expected=conflict.read_bytes();conflict.write_bytes(b'unknown deployed source')
            result=subprocess.run(apply,capture_output=True,timeout=15)
            self.assertNotEqual(result.returncode,0)
            self.assertEqual(conflict.read_bytes(),b'unknown deployed source')
            for name,entry in manifest.items():
                if name!='modules/iqs_search/fetch.mjs':self.assertEqual(hashlib.sha256((app/name).read_bytes()).hexdigest(),entry['after'])


if __name__=='__main__':unittest.main()
