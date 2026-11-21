import unittest

class MailAssociationBackfillTests(unittest.TestCase):
    def test_saved_account_reads_existing_key_without_initialization(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from cryptography.fernet import Fernet
        from app.mail import setup

        with TemporaryDirectory() as directory:
            private = Path(directory)
            key = Fernet.generate_key()
            (private / 'encryption.key').write_bytes(key)
            (private / 'cxw.enc').write_bytes(Fernet(key).encrypt(json.dumps({'address': 'cxw@example.test'}).encode()))
            with patch.object(setup, 'PRIVATE', private), \
                    patch.object(setup, 'key_file', side_effect=AssertionError('read must not initialize')), \
                    patch('app.mail.accounts.account_configs', return_value={'cxw': {}}):
                self.assertEqual(setup.saved_account('cxw'), {'address': 'cxw@example.test'})

    def test_confirmed_first_touch_uses_one_external_address_without_mutating_row(self):
        from scripts.mail_association_backfill import confirmed_first_touch_row
        row = {'mailbox': 'sales@us.example', 'recipient_emails': ['contact@them.example'], 'raw_data': {}}
        evidence = confirmed_first_touch_row(row)
        self.assertEqual(evidence['raw_data']['address_headers_v1'],
                         {'to': ['contact@them.example'], 'cc': []})
        self.assertEqual(row['raw_data'], {})
        followup = {**row, 'refs': ['a-message-id']}
        self.assertIs(confirmed_first_touch_row(followup), followup)
        multiple = {**row, 'recipient_emails': ['a@them.example', 'b@them.example']}
        self.assertIs(confirmed_first_touch_row(multiple), multiple)

    def test_pg_prepare_resolves_legacy_lead_before_any_sheet_binding_lookup(self):
        from unittest.mock import Mock, patch
        from scripts import mail_association_backfill as backfill

        cursor = Mock()
        principal = Mock(userid='cxw')
        row = {'lead_id': None, 'direction': 'outbound', 'raw_data': {'address_headers_v1': {'to': ['pat@example.com'], 'cc': []}},
               'mailbox': 'sales@utide.example'}
        with patch.object(backfill, 'projection_gate', return_value=True), \
                patch.object(backfill, 'candidates', return_value=([{'id': 20}], [])), \
                patch.object(backfill, 'visible_lead', return_value={'screening_id': 'LS-000020'}):
            state, desired, link = backfill.resolve(cursor, row, principal, row['mailbox'], pg_only=True)
        self.assertEqual(state, 'pg_link_ready')
        self.assertIsNone(desired)
        self.assertEqual(link['lead_id'], 20)
        cursor.execute.assert_not_called()
