import unittest
from unittest.mock import MagicMock
from scripts.migrate_mail_sending import migrate,ROOT,VERSION
import hashlib

class MigrationTests(unittest.TestCase):
    def conn(self,values):
        conn=MagicMock();responses=[]
        for value in values:
            result=MagicMock();result.fetchone.return_value=value;responses.append(result)
        conn.execute.side_effect=responses;return conn
    def test_preview_does_not_write(self):
        conn=self.conn([('utide_test',),('mail_pilot_actions',),('versions',),None,(None,)])
        self.assertEqual(migrate(conn,'utide_test')['state'],'preview')
        self.assertFalse(any('CREATE' in call.args[0] or 'INSERT' in call.args[0] for call in conn.execute.call_args_list))
    def test_wrong_database_and_unknown_existing_table_stop(self):
        with self.assertRaises(ValueError):migrate(self.conn([('utide_crm',)]),'utide_test',True)
        conn=self.conn([('utide_test',),('actions',),('versions',),None,('existing',)])
        with self.assertRaises(ValueError):migrate(conn,'utide_test')
    def test_existing_registered_version_is_idempotent(self):
        digest=hashlib.sha256((ROOT/'sql/025_mail_send_actions.sql').read_text(encoding='utf-8').encode()).hexdigest()
        conn=self.conn([('utide_test',),('actions',),('versions',),(digest,)])
        self.assertEqual(migrate(conn,'utide_test')['state'],'already_applied')
