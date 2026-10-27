import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from scripts.build_company_research_release import ROOT,payload
from scripts.build_mail_html_browserless_release import archive_files

class CompanyReleaseTests(unittest.TestCase):
    def test_known_layered_base_keeps_html_code_and_unknown_base_is_not_changed(self):
        files=payload();manifest=json.loads(files['backend-manifest.json'])
        self.assertIn('app/mail/pilot.py',manifest)
        self.assertIn('app/mail/batch.py',manifest)
        self.assertIn('skills/utide-first-contact-email/SKILL.md',json.loads(files['skills-manifest.json']))
        for line in files['SHA256SUMS'].decode().splitlines():
            digest,name=line.split('  ',1);self.assertEqual(hashlib.sha256(files[name]).hexdigest(),digest)
        staging=ROOT/'.private/company-release-tests';staging.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=staging) as folder:
            root=Path(folder);package=root/'package';app=root/'app'
            for name,data in files.items():
                target=package/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
            baseline={}
            for archive in ['utide-mail-release-20261024-v5-r1.tar.gz','utide-mail-html-draft-20261026-r2.tar.gz','utide-mail-html-browserless-20261026-r3.tar.gz']:
                baseline.update(archive_files(ROOT/'dist'/archive))
            for name in manifest:
                if name in baseline:
                    target=app/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(baseline[name])
            marker=app/'app/mail/pilot.py'
            command=[sys.executable,str(package/'apply_backend.py'),'--root',str(app),'--image-build']
            result=subprocess.run(command,capture_output=True,timeout=20)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr);self.assertEqual(marker.read_bytes(),files['app/mail/pilot.py'])
            changed=app/'app/api.py';changed.write_bytes(b'unknown deployed customization')
            before={name:(app/name).read_bytes() for name in manifest}
            result=subprocess.run(command,capture_output=True,timeout=20)
            self.assertNotEqual(result.returncode,0)
            self.assertEqual({name:(app/name).read_bytes() for name in manifest},before)
