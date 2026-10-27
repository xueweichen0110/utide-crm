"""Administrator terminal binding; synthetic credentials and no real mailbox."""
import contextlib
import importlib
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


class TerminalBindingTests(unittest.TestCase):
    def test_empty_signature_is_saved_without_history_queue(self):
        from app.mail import setup
        env={'UTIDE_MAIL_ACCOUNTS_JSON':'{"pilot-a":{"address":"a@example.test","password_env":"PILOT_A_PASSWORD"}}',
             'MAIL_SETUP_PUBLIC_URL':'https://setup.example.test'}
        with TemporaryDirectory() as folder,patch.object(setup,'PRIVATE',Path(folder)/'store'), \
             patch.dict(os.environ,env),patch.object(setup,'authorized'),patch.object(setup.imaplib,'IMAP4_SSL'), \
             patch('app.mail.store.MailStore') as store:
            token=setup.issue('pilot-a').split('#')[1]
            result=setup.save_account(token,'synthetic-secret','')
            self.assertNotIn('signature',setup.saved_account('pilot-a'))
            self.assertEqual(result['sync_status'],'not_requested')
            store.return_value.request_sync.assert_not_called()

    def test_cli_exists(self):
        self.assertIsNotNone(importlib.util.find_spec('scripts.bind_mail_account'))

    def test_terminal_binding_reuses_encryption_without_https(self):
        from scripts import bind_mail_account as cli
        from app.mail import setup
        env = {'UTIDE_MAIL_ACCOUNTS_JSON':'{"pilot-a":{"address":"a@example.test","password_env":"PILOT_A_PASSWORD"}}',
               'UTIDE_MAIL_PILOT_USERS':'pilot-a','MAIL_SETUP_PUBLIC_URL':''}
        output = io.StringIO()
        with TemporaryDirectory() as directory, patch.dict(os.environ,env), \
             patch.object(setup,'PRIVATE',Path(directory)/'store'), \
             patch.object(setup,'authorized'), patch.object(setup.imaplib,'IMAP4_SSL') as imap, \
             patch('app.access_control.load_principal'), patch('app.mail.accounts.authorize_mail'), \
             patch('app.mail.store.MailStore') as store, \
             patch.object(cli.sys.stdin,'isatty',return_value=True), \
             patch('builtins.input',side_effect=['YES']), \
             patch.object(cli.getpass,'getpass',return_value='synthetic-authorization-secret'), \
             contextlib.redirect_stdout(output):
            self.assertEqual(cli.main(['--userid','pilot-a']),0)
            self.assertNotIn('signature',setup.saved_account('pilot-a'))
            self.assertNotIn(b'synthetic-authorization-secret',(Path(directory)/'store/pilot-a.enc').read_bytes())
            imap.return_value.login.assert_called_once_with('a@example.test','synthetic-authorization-secret')
            store.return_value.request_sync.assert_not_called()
            with setup.db() as conn:
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM invitations').fetchone()[0],0)
        self.assertNotIn('synthetic-authorization-secret',output.getvalue())

    def test_noninteractive_input_is_rejected_before_reading_credentials(self):
        from scripts import bind_mail_account as cli
        with patch.object(cli.sys.stdin,'isatty',return_value=False), \
             patch.object(cli.getpass,'getpass') as password, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(['--userid','pilot-a']),1)
            password.assert_not_called()

    def test_cli_checks_permission_before_asking_for_authorization_code(self):
        from scripts import bind_mail_account as cli
        from app.mail import setup
        with patch.object(cli.sys.stdin,'isatty',return_value=True), \
             patch.object(setup,'authorized',side_effect=ValueError('未授权')), \
             patch.object(cli.getpass,'getpass') as password, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(['--userid','pilot-a']),1)
            password.assert_not_called()

    def test_cancel_does_not_read_password_or_create_invitation(self):
        from scripts import bind_mail_account as cli
        from app.mail import setup
        env={'UTIDE_MAIL_ACCOUNTS_JSON':'{"pilot-a":{"address":"a@example.test","password_env":"PILOT_A_PASSWORD"}}'}
        with patch.dict(os.environ,env), patch.object(cli.sys.stdin,'isatty',return_value=True), \
             patch.object(setup,'authorized'), patch('builtins.input',return_value='NO'), \
             patch.object(cli.getpass,'getpass') as password, patch.object(setup,'db') as db, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(['--userid','pilot-a']),0)
            password.assert_not_called()
            db.assert_not_called()

    def test_failed_login_preserves_existing_binding_and_hides_exception(self):
        from scripts import bind_mail_account as cli
        from app.mail import setup
        env={'UTIDE_MAIL_ACCOUNTS_JSON':'{"pilot-a":{"address":"a@example.test","password_env":"PILOT_A_PASSWORD"}}'}
        output=io.StringIO()
        with TemporaryDirectory() as directory, patch.dict(os.environ,env), \
             patch.object(setup,'PRIVATE',Path(directory)/'store'), \
             patch.object(setup,'authorized'), patch.object(setup.imaplib,'IMAP4_SSL') as imap, \
             patch.object(cli.sys.stdin,'isatty',return_value=True), \
             patch('builtins.input',side_effect=['YES']), \
             patch.object(cli.getpass,'getpass',return_value='synthetic-secret'), \
             contextlib.redirect_stdout(output):
            setup.PRIVATE.mkdir()
            prior=setup.PRIVATE/'pilot-a.enc'
            prior.write_bytes(b'existing-encrypted-binding')
            imap.return_value.login.side_effect=RuntimeError('synthetic-secret')
            self.assertEqual(cli.main(['--userid','pilot-a']),1)
            self.assertEqual(prior.read_bytes(),b'existing-encrypted-binding')
            with setup.db() as conn:
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM invitations').fetchone()[0],0)
        self.assertNotIn('synthetic-secret',output.getvalue())
