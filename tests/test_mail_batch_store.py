import unittest
from unittest.mock import MagicMock, patch


class StoreTests(unittest.TestCase):
    def test_null_confirmation_parameter_has_explicit_postgres_type(self):
        from app.mail.batch_store import BatchStore
        db=MagicMock()
        with patch('app.mail.batch_store.get_connection') as connect:
            connect.return_value.__enter__.return_value=db
            BatchStore().set_batch('actor','a@example.com','batch','generating')
        query,params=db.execute.call_args.args
        self.assertIsNone(params[5])
        self.assertNotIn('WHEN %s IS NULL',query)
        self.assertIn('WHEN %s::text IS NULL',query)

    def test_mutation_uses_owner_mailbox_version_and_invalidates_confirmation(self):
        from app.mail.batch_store import BatchStore
        db=MagicMock()
        db.cursor.return_value.__enter__.return_value.fetchone.return_value={'id':'one'}
        with patch('app.mail.batch_store.get_connection') as connect:
            connect.return_value.__enter__.return_value=db
            BatchStore().edit('actor','a@example.com','batch',1,2,'Subject','Body')
        calls=[str(c) for c in db.cursor.return_value.__enter__.return_value.execute.call_args_list]
        self.assertTrue(any('actor_userid' in s and 'mailbox' in s and 'version' in s for s in calls))
        self.assertTrue(any('confirmation' in s for s in calls))

    def test_wrong_or_production_database_is_rejected(self):
        from scripts.migrate_mail_batches import migrate
        db=MagicMock()
        db.execute.return_value.fetchone.return_value=('utide_crm',)
        with self.assertRaises(ValueError): migrate(db,'utide_crm')

    def test_confirmation_claim_is_conditional(self):
        from app.mail.batch_store import BatchStore
        db=MagicMock()
        db.cursor.return_value.__enter__.return_value.fetchone.return_value=None
        with patch('app.mail.batch_store.get_connection') as connect:
            connect.return_value.__enter__.return_value=db
            self.assertIsNone(BatchStore().claim_confirmation('actor','a@example.com','digest'))
        query=str(db.cursor.return_value.__enter__.return_value.execute.call_args)
        for part in ('expires_at','confirmation','actor_userid','mailbox','review'):
            self.assertIn(part,query)
