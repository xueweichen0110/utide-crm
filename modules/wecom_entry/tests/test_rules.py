import unittest
from pathlib import Path
from modules.wecom_entry.tools.install_rules import build_rules

ROOT=Path(__file__).resolve().parents[3]

class RulesTests(unittest.TestCase):
    def test_compact_scope_upgrades_expanded_v5_and_keeps_mail_details_in_skills(self):
        old=(Path(__file__).parent/'fixtures/rules-v5-expanded.md').read_bytes()
        fragment=(ROOT/'modules/wecom_entry/runtime/AGENTS.fragment.md').read_bytes()
        result=build_rules(b'# Team rules\n'+old+b'\n# Footer',fragment)
        self.assertTrue(result.startswith(b'# Team rules\n'))
        self.assertTrue(result.endswith(b'\n# Footer'))
        self.assertLess(len(fragment),len(old)*0.45)
        self.assertNotIn(b'research_action',fragment)
        self.assertNotIn(b'confirmation_token',fragment)
        for name in ('utide-first-contact-email','utide-inquiry-reply'):
            skill=(ROOT/'openclaw-handoff/workspace/wecom-crm/skills'/name/'SKILL.md').read_text(encoding='utf-8')
            self.assertIn('draft_created',skill)
            self.assertIn('签名',skill)
        self.assertEqual(build_rules(result,fragment),result)

    def test_reviewed_server_rules_preserve_custom_team_rules_and_accept_crlf(self):
        old=(Path(__file__).parent/'fixtures/rules-server-20261024.md').read_bytes()
        fragment=(ROOT/'modules/wecom_entry/runtime/AGENTS.fragment.md').read_bytes()
        for section in (old, old.replace(b'\n', b'\r\n')):
            prefix='# 团队定制规则\n不要修改这里\n'.encode()
            suffix=b'\n# Custom footer\n'
            result=build_rules(prefix+section+suffix,fragment)
            self.assertTrue(result.startswith(prefix))
            self.assertTrue(result.endswith(suffix))
            self.assertIn('本人已绑定且获授权的邮箱'.encode(),result)
            self.assertEqual(build_rules(result,fragment),result)
        with self.assertRaises(ValueError):
            build_rules(old.replace('签名可选'.encode(),'定制签名'.encode()),fragment)

    def test_previous_file_summary_v2_rules_can_upgrade_without_erasing_custom_rules(self):
        import tarfile
        with tarfile.open(ROOT/'dist/wecom-entry-v2-file-summary/utide-wecom-entry-20261022-v2.tar.gz') as archive:
            old=archive.extractfile('utide-wecom-entry-20261022-v2/modules/wecom_entry/runtime/AGENTS.fragment.md').read()
        fragment=(ROOT/'modules/wecom_entry/runtime/AGENTS.fragment.md').read_bytes()
        updated=build_rules(b'# Before\n'+old+b'# After\n',fragment)
        self.assertTrue(updated.startswith(b'# Before\n'))
        self.assertTrue(updated.endswith(b'# After\n'))
        self.assertIn('仅表示疑似重复'.encode(),updated)

    def test_new_rules_are_concise_and_preserve_existing_workspace(self):
        fragment=(ROOT/'modules/wecom_entry/runtime/AGENTS.fragment.md').read_bytes()
        self.assertIn('不推荐替代应用'.encode(),fragment)
        existing=b'# Original workspace\nOther rules\n'
        updated=build_rules(existing,fragment)
        self.assertTrue(updated.startswith(existing))
        self.assertEqual(build_rules(updated,fragment),updated)

    def test_known_v1_scope_upgrades_in_place_and_unknown_scope_is_rejected(self):
        import tarfile
        with tarfile.open(ROOT/'dist/utide-wecom-entry-20261022-v1.tar.gz') as archive:
            old=archive.extractfile('utide-wecom-entry-20261022-v1/modules/wecom_entry/runtime/AGENTS.fragment.md').read()
        fragment=(ROOT/'modules/wecom_entry/runtime/AGENTS.fragment.md').read_bytes()
        existing=b'# Before\n'+old+b'\n# After\n'
        updated=build_rules(existing,fragment)
        self.assertTrue(updated.startswith(b'# Before\n'))
        self.assertTrue(updated.endswith(b'\n# After\n'))
        self.assertNotIn(b'UTIDE_SALES_SCOPE_V1',updated)
        self.assertIn(b'UTIDE_SALES_SCOPE_V2',updated)
        with self.assertRaises(ValueError): build_rules(existing.replace('默认用'.encode(),'已定制用'.encode()),fragment)
        with self.assertRaises(ValueError): build_rules(existing+old,fragment)

    def test_known_weather_v2_rules_upgrade_and_preserve_other_rules(self):
        import tarfile
        with tarfile.open(ROOT/'dist/utide-wecom-entry-20261022-v2.tar.gz') as archive:
            old=archive.extractfile('utide-wecom-entry-20261022-v2/modules/wecom_entry/runtime/AGENTS.fragment.md').read()
        fragment=(ROOT/'modules/wecom_entry/runtime/AGENTS.fragment.md').read_bytes()
        original=b'# Before\n'+old+b'# After\n'
        upgraded=build_rules(original,fragment)
        self.assertTrue(upgraded.endswith(b'# After\n'))
        self.assertIn(fragment.rstrip(),upgraded)
        self.assertEqual(build_rules(upgraded,fragment),upgraded)

if __name__=='__main__': unittest.main()
