"""正式迁移运行器的目标库守卫测试：不需要数据库连接，只校验拒绝逻辑与文件在位。"""
import re
import unittest
from pathlib import Path

from scripts.migrate_mail_production import PRODUCTION_DATABASE, ROOT, VERSIONS, check_target, digests


def sql_without_comments(path):
    text = (ROOT / path).read_text(encoding='utf-8')
    return '\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('--'))


class TargetGuardTest(unittest.TestCase):
    def test_production_name_accepted_only_in_production_mode(self):
        check_target('utide_crm', 'utide_crm', False)
        with self.assertRaises(ValueError):
            check_target(PRODUCTION_DATABASE, PRODUCTION_DATABASE, True)

    def test_rehearsal_requires_rehearsal_suffix(self):
        check_target('utide_crm_rehearsal', 'utide_crm_rehearsal', True)
        check_target('utide_crm_copy', 'utide_crm_copy', True)
        with self.assertRaises(ValueError):
            check_target('utide_crm', 'utide_crm', True)

    def test_test_and_dev_databases_always_rejected(self):
        for name in ('utide_crm_test', 'utide_test', 'utide_crm_dev'):
            for rehearsal in (False, True):
                with self.assertRaises(ValueError):
                    check_target(name, name, rehearsal)

    def test_requested_and_actual_must_match(self):
        with self.assertRaises(ValueError):
            check_target('utide_test', 'utide_crm', False)


class MigrationFileTest(unittest.TestCase):
    def test_version_files_and_digests_present(self):
        self.assertEqual([item['version'] for item in VERSIONS],
                         ['020_mail_production_upgrade', '021_message_id_constraint'])
        for item in VERSIONS:
            self.assertTrue((ROOT / item['path']).is_file(), item['path'])
        self.assertEqual(len(digests()), len(VERSIONS))

    def test_only_021_is_gated(self):
        gated = {item['version']: item['gated'] for item in VERSIONS}
        self.assertFalse(gated['020_mail_production_upgrade'])
        self.assertTrue(gated['021_message_id_constraint'])

    def test_020_pins_production_database_and_avoids_if_not_exists_masking(self):
        text = sql_without_comments('sql/020_mail_production_upgrade.sql')
        self.assertIn("current_database() <> 'utide_crm'", text)
        self.assertNotIn('IF NOT EXISTS', text)
        self.assertNotIn('customer_email_interactions_message_id_key', text)
        self.assertNotIn('INSERT INTO agent_users', text)
        self.assertNotIn('INSERT INTO user_resource_permissions', text)

    def test_021_only_drops_the_named_constraint(self):
        text = sql_without_comments('sql/021_message_id_constraint.sql')
        self.assertIn('DROP CONSTRAINT customer_email_interactions_message_id_key', text)
        self.assertIsNone(re.search(r'(CREATE\s+(?:TABLE|INDEX|UNIQUE INDEX|VIEW)|ADD COLUMN)\s+IF NOT EXISTS', text))


if __name__ == '__main__':
    unittest.main()
