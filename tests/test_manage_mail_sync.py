import contextlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock,patch
import unittest
from scripts import manage_mail_sync as cli
from app.mail import sync_control


class ManageSyncTests(unittest.TestCase):
    def test_preview_never_accesses_database_or_mailbox(self):
        with patch('app.db.get_connection') as db,contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(['history','--userid','a']),0)
            db.assert_not_called()

    def test_history_is_explicit_admin_action_and_defaults_to_thirty_days(self):
        principal=MagicMock()
        with patch('app.access_control.load_principal',return_value=principal), \
             patch('app.mail.pilot.PilotService') as pilot, \
             patch('app.mail.store.MailStore') as store, \
             patch('app.mail.accounts.account_configs',return_value={'a':{'sent_folder':'Sent'}}), \
             patch.object(sync_control,'require_ready'),contextlib.redirect_stdout(io.StringIO()):
            pilot.return_value.authorize.return_value='a@example.test'
            self.assertEqual(cli.main(['history','--userid','a','--apply']),0)
            store.return_value.request_sync.assert_called_once_with(principal,'a@example.test',['INBOX','Sent'],30,expected_database='utide_crm')

    def test_history_database_guard_runs_before_modifying_any_checkpoint(self):
        from app.mail.store import MailStore
        principal=MagicMock()
        with patch('app.mail.store.get_connection') as get:
            cur=get.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
            cur.fetchone.return_value=('utide_test',)
            with self.assertRaisesRegex(ValueError,'数据库不一致'):
                MailStore().request_sync(principal,'a@example.test',['INBOX'],30,expected_database='utide_crm')
            self.assertFalse(any('INSERT' in call.args[0] or 'UPDATE' in call.args[0] for call in cur.execute.call_args_list))

    def test_prepare_preserves_messages_and_second_run_preserves_checkpoints(self):
        with TemporaryDirectory() as folder,patch.object(sync_control,'READY',Path(folder)/'ready'), \
             patch('app.db.get_connection') as get, \
             patch('app.mail.accounts.account_configs',return_value={'a':{'address':'a@example.test'}}), \
             patch('app.mail.pilot.pilot_users',return_value=['a']),contextlib.redirect_stdout(io.StringIO()):
            conn=get.return_value.__enter__.return_value
            cur=conn.cursor.return_value.__enter__.return_value
            cur.fetchone.side_effect=[('utide_crm',),None,(True,['actor_userid','mailbox','folder','uidvalidity','uid']),(True,)]
            cli.prepare('utide_crm')
            self.assertEqual(sync_control.READY.read_text().strip(),'future-v1')
            queries=[call.args[0] for call in cur.execute.call_args_list]
            self.assertTrue(any('UPDATE mail_pilot_sync' in q for q in queries))
            self.assertFalse(any('DELETE' in q or 'UPDATE customer_email_interactions' in q for q in queries))
            first=get.call_count
            cli.prepare('utide_crm')
            self.assertEqual(get.call_count,first)

    def test_legacy_global_unique_constraint_blocks_activation(self):
        with TemporaryDirectory() as folder,patch.object(sync_control,'READY',Path(folder)/'ready'), \
             patch('app.db.get_connection') as get, \
             patch('app.mail.accounts.account_configs',return_value={}), \
             patch('app.mail.pilot.pilot_users',return_value=[]):
            cur=get.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
            cur.fetchone.side_effect=[('utide_crm',),(1,)]
            with self.assertRaisesRegex(ValueError,'唯一约束'): cli.prepare('utide_crm')
            self.assertFalse(sync_control.READY.exists())


if __name__=='__main__': unittest.main()
