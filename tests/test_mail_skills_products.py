import hashlib
from pathlib import Path
import re
import unittest
import yaml
from scripts.build_mail_skills_products_package import payload,ROOT


class SkillPackageTests(unittest.TestCase):
    def test_all_local_references_resolve_and_descriptions_route_correctly(self):
        files=payload()
        for name,content in files.items():
            if not name.endswith('/SKILL.md'): continue
            text=content.decode()
            front=yaml.safe_load(text.split('---',2)[1])
            self.assertEqual(front['name'],Path(name).parent.name)
            self.assertIn('询盘',front['description'])
            for link in re.findall(r'\]\((references/[^)]+)\)',text):
                self.assertIn((Path(name).parent/link).as_posix(),files)

    def test_product_preserved_and_consistent_and_package_no_private_data(self):
        files=payload()
        source=Path('D:/公司资料/Utide_产品介绍.md').read_bytes()
        self.assertEqual(files['Utide_产品介绍.md'],source)
        for skill in ('utide-first-contact-email','utide-inquiry-reply'):
            self.assertEqual(files[f'skills/{skill}/references/products.md'],source)
        for line in files['SHA256SUMS'].decode().splitlines():
            digest,name=line.split('  ',1)
            self.assertEqual(hashlib.sha256(files[name]).hexdigest(),digest)
        self.assertFalse(any('.private/' in p or '.env' in p for p in files))
        self.assertNotIn(b'\r\n',files['install-workspace-skills.sh'])

    def test_reply_uses_real_mail_checks_and_no_automatic_reassociation_promise(self):
        files=payload()
        text=files['skills/utide-inquiry-reply/SKILL.md'].decode()
        for fragment in ('reply_id','message_id','mp.','完整','不发送','不要求已登记客户','无须先ensure'):
            self.assertIn(fragment,text)
        first=files['skills/utide-first-contact-email/SKILL.md'].decode()
        for fragment in ('v1.8','products.md','mail_batch_action','mb.','≥95.0%'):
            self.assertIn(fragment,first)
        self.assertIn(b'lockfix-v2',files['Dockerfile.api'])
        self.assertIn(b'lockfix-v2',files['Dockerfile.idle'])

    def test_batch_generation_includes_product_reference(self):
        from app.mail.batch_generation import approved_facts
        text,digest=approved_facts()
        self.assertIn('products.md',text)
        self.assertIn('U6801',text)
        self.assertEqual(len(digest),64)
