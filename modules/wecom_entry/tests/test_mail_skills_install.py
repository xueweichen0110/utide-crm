import tarfile
import tempfile
from pathlib import Path
import unittest
from modules.wecom_entry.tools.install_mail_skills import build_plan,PREVIOUS,ROOT

class MailSkillInstallTests(unittest.TestCase):
    def test_actual_acceptance_v1_crlf_skills_upgrade_to_merge_rules(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace=Path(folder)
            with tarfile.open(ROOT/'dist/utide-mail-acceptance-fix-20261024-v1.tar.gz') as archive:
                for name in ('utide-first-contact-email','utide-inquiry-reply','utide-company-research'):
                    relative=f'skills/{name}/SKILL.md';target=workspace/relative;target.parent.mkdir(parents=True)
                    target.write_bytes(archive.extractfile('utide-mail-acceptance-fix-20261024-v1/openclaw-handoff/workspace/wecom-crm/'+relative).read())
            plan=build_plan(workspace)
            self.assertEqual(len(plan),2)
            for data in plan.values():self.assertIn(b'draft_merge_conflict',data)

    def test_deployed_mailbox_skills_from_compat_package_upgrade(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace=Path(folder)
            with tarfile.open(ROOT/'dist/wecom-entry-v2-mailbox-drafts/utide-wecom-entry-v2-skills-compat-20261022.tar.gz') as archive:
                for skill in PREVIOUS:
                    target=workspace/f'skills/{skill}/SKILL.md'
                    target.parent.mkdir(parents=True)
                    target.write_bytes(archive.extractfile('openclaw-handoff/workspace/wecom-crm/skills/'+skill+'/SKILL.md').read())
            plan=build_plan(workspace)
            self.assertEqual(len(plan),3)
            self.assertIn(b'v1.8',plan['skills/utide-first-contact-email/SKILL.md'])
            self.assertIn(b'v1.2',plan['skills/utide-inquiry-reply/SKILL.md'])

    def test_reviewed_deployed_variant_and_crlf_upgrade_preserve_language_rules(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace=Path(folder)
            with tarfile.open(ROOT/'dist/utide-mail-skills-products-20261021-v1.tar.gz') as archive:
                for skill in PREVIOUS:
                    target=workspace/f'skills/{skill}/SKILL.md'
                    target.parent.mkdir(parents=True)
                    data=archive.extractfile('utide-mail-skills-products-20261021-v1/skills/'+skill+'/SKILL.md').read()
                    if skill=='utide-first-contact-email':
                        data=(ROOT/'modules/wecom_entry/tests/fixtures/first-contact-deployed-v1.5.md').read_bytes()
                    target.write_bytes(data.replace(b'\n',b'\r\n'))
            plan=build_plan(workspace)
            self.assertIn(b'SOUL.md',plan['skills/utide-first-contact-email/SKILL.md'])
            self.assertEqual(len(plan),3)
            target=workspace/'skills/utide-first-contact-email/SKILL.md'
            target.write_bytes(target.read_bytes()+b'\ncustom instruction\n')
            with self.assertRaises(ValueError): build_plan(workspace)

    def test_known_skills_upgrade_idempotently_without_touching_references(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace=Path(folder)
            with tarfile.open(ROOT/'dist/utide-mail-skills-products-20261021-v1.tar.gz') as archive:
                for skill in PREVIOUS:
                    target=workspace/f'skills/{skill}/SKILL.md'
                    target.parent.mkdir(parents=True)
                    target.write_bytes(archive.extractfile('utide-mail-skills-products-20261021-v1/skills/'+skill+'/SKILL.md').read())
                    (target.parent/'references').mkdir()
                    (target.parent/'references/products.md').write_bytes(b'untouched synthetic approved facts')
            plan=build_plan(workspace)
            self.assertEqual(len(plan),3)
            for name,data in plan.items():
                (workspace/name).parent.mkdir(parents=True,exist_ok=True)
                (workspace/name).write_bytes(data)
            self.assertEqual(build_plan(workspace),{})
            for skill in PREVIOUS:
                self.assertEqual((workspace/f'skills/{skill}/references/products.md').read_bytes(),b'untouched synthetic approved facts')
            (workspace/'skills/utide-inquiry-reply/SKILL.md').write_bytes(b'custom instructions')
            with self.assertRaises(ValueError): build_plan(workspace)

if __name__=='__main__': unittest.main()
