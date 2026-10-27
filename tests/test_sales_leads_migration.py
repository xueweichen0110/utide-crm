import unittest
from unittest.mock import Mock


class MigrationGuards(unittest.TestCase):
    def test_target_name_and_version_are_required_before_mutation(self):
        from scripts.migrate_sales_leads import check_target, migrate
        for actual,expected in (('utide_crm','utide_crm'),('other_test','utide_test'),('utide_test','')):
            with self.subTest(actual=actual),self.assertRaises(ValueError): check_target(actual,expected)
        check_target('utide_test','utide_test')
        conn=Mock()
        conn.execute.return_value.fetchone.return_value=('utide_crm',)
        with self.assertRaises(ValueError):migrate(conn,'utide_crm',True)
        self.assertEqual(conn.execute.call_count,1)


if __name__=='__main__':unittest.main()
