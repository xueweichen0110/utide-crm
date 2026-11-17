import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from app.mail.roster_import import RosterImportService


class CancelTests(unittest.TestCase):
    def service(self, state='preview', actor='u'):
        conn = MagicMock()
        conn.__enter__.return_value = conn
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchall.return_value = [{'actor_userid': actor, 'payload': {'batch_code':'MI-1'}}]
        cur.fetchone.return_value = {'batch_code':'MI-1','actor_userid':actor,'state':state}
        return RosterImportService(connect=lambda:conn,
            principal_loader=lambda _:SimpleNamespace(userid='u')), cur

    def test_batch_cancel_locks_previews_before_batch(self):
        s,c = self.service()
        with patch('app.mail.roster_import.audit'):
            result=s.cancel(SimpleNamespace(userid='u'), batch_code='MI-1')
        self.assertEqual(result['state'],'roster_cancelled')
        queries=[x.args[0] for x in c.execute.call_args_list]
        self.assertIn('mail_prospect_previews',queries[0])
        self.assertIn('FOR UPDATE',queries[0])
        self.assertIn('mail_import_batches',queries[1])

    def test_repeated_cancel_is_idempotent(self):
        s,_=self.service('cancelled')
        self.assertEqual(s.cancel(SimpleNamespace(userid='u'), batch_code='MI-1')['state'],'already_cancelled')

    def test_imported_cannot_be_cancelled(self):
        s,c=self.service('imported')
        self.assertEqual(s.cancel(SimpleNamespace(userid='u'), batch_code='MI-1')['state'],'already_processed')
        self.assertFalse(any(x.args[0].lstrip().startswith('UPDATE') for x in c.execute.call_args_list))

    def test_other_actor_is_hidden(self):
        s,_=self.service(actor='other')
        with self.assertRaises(ValueError):s.cancel(SimpleNamespace(userid='u'),batch_code='MI-1')

    def test_mixed_locator_rejected(self):
        s,_=self.service()
        with self.assertRaises(ValueError):s.cancel(SimpleNamespace(userid='u'),'ri.'+'a'*32,batch_code='MI-1')
