"""IDLE notifications use synthetic connections; no mailbox or database access."""
import contextlib
import io
import json
import os
import threading
import unittest
from unittest.mock import MagicMock, patch

from app.mail import idle


class MailIdleTests(unittest.TestCase):
    def test_arrival_requests_sync_but_flags_do_not_and_folder_is_read_only(self):
        stop, pending = threading.Event(), threading.Event()
        box = MagicMock()
        box.idle_done.return_value = (b'OK', [])
        observed = []

        def receive(timeout):
            observed.append(pending.is_set())
            pending.clear()
            if len(observed) == 1:
                return [(1, b'FETCH', (b'FLAGS', (b'\\Seen',)))]
            if len(observed) == 2:
                return [(2, b'EXISTS'), (1, b'RECENT')]
            stop.set()
            return []

        box.idle_check.side_effect = receive
        with patch.object(idle, 'open_idle') as connect, patch.object(idle, 'authorize_mail'), \
             contextlib.redirect_stdout(io.StringIO()):
            connect.return_value.__enter__.return_value = box
            idle.listen('pilot-a', 'Sent Messages', pending, stop)
        self.assertEqual(observed, [True, False, True])
        connect.assert_called_once_with('pilot-a')
        box.select_folder.assert_called_once_with('Sent Messages', readonly=True)
        box.idle_done.assert_called_once()

    def test_disconnect_reconnects_and_requests_catchup_without_logging_exception(self):
        stop, pending = threading.Event(), threading.Event()
        first, second = MagicMock(), MagicMock()
        first.idle_check.side_effect = OSError('synthetic-private-password')
        second.idle_done.return_value = (b'OK', [])

        def receive(timeout):
            self.assertTrue(pending.is_set())
            stop.set()
            return []

        second.idle_check.side_effect = receive
        output = io.StringIO()
        with patch.object(idle, 'open_idle') as connect, patch.object(idle, 'authorize_mail'), \
             patch.object(idle, 'RETRY_SECONDS', 0), contextlib.redirect_stdout(output):
            connect.side_effect = [contextlib.nullcontext(first), contextlib.nullcontext(second)]
            idle.listen('pilot-a', 'INBOX', pending, stop)
        self.assertEqual(connect.call_count, 2)
        self.assertNotIn('synthetic-private-password', output.getvalue())
        self.assertIn('reconnecting', output.getvalue())

    def test_notifications_returned_when_leaving_idle_are_not_lost(self):
        stop, pending = threading.Event(), threading.Event()
        box = MagicMock()
        box.idle_done.return_value = (b'OK', [(3, b'EXISTS')])

        def receive(timeout):
            pending.clear()
            stop.set()
            return []

        box.idle_check.side_effect = receive
        with patch.object(idle, 'open_idle') as connect, patch.object(idle, 'authorize_mail'), \
             contextlib.redirect_stdout(io.StringIO()):
            connect.return_value.__enter__.return_value = box
            idle.listen('pilot-a', 'INBOX', pending, stop)
        self.assertTrue(pending.is_set())

    def test_idle_is_renewed_and_permission_is_rechecked_without_syncing_on_flags(self):
        stop, pending = threading.Event(), threading.Event()
        box, clock = MagicMock(), [0]
        box.idle_done.return_value = (b'OK', [])

        def receive(timeout):
            clock[0] = 2
            pending.clear()
            return [(1, b'FETCH', ())]

        def enter():
            if box.idle.call_count == 2:
                stop.set()

        box.idle.side_effect = enter
        box.idle_check.side_effect = receive
        with patch.object(idle, 'open_idle') as connect, patch.object(idle, 'authorize_mail') as authorize, \
             patch.object(idle, 'RENEW_SECONDS', 1), \
             patch.object(idle.time, 'monotonic', side_effect=lambda: clock[0]), \
             contextlib.redirect_stdout(io.StringIO()):
            connect.return_value.__enter__.return_value = box
            idle.listen('pilot-a', 'INBOX', pending, stop)
        self.assertEqual(box.idle.call_count, 2)
        self.assertEqual(box.idle_done.call_count, 2)
        self.assertEqual(authorize.call_count, 2)
        self.assertFalse(pending.is_set())

    def test_sync_drains_full_batches_and_preserves_an_arrival_during_sync(self):
        stop, pending = threading.Event(), threading.Event()
        pending.set()
        actors = []

        def sync(actor):
            actors.append(actor)
            if len(actors) == 1:
                return {'status': 'ok', 'processed': 100}
            if len(actors) == 2:
                pending.set()  # arrival while this batch is being persisted
                return {'status': 'ok', 'processed': 1}
            stop.set()
            return {'status': 'ok', 'processed': 0}

        with patch.object(idle, 'sync_user', side_effect=sync), \
             contextlib.redirect_stdout(io.StringIO()):
            idle.sync_pending('pilot-a', pending, stop)
        self.assertEqual(actors, ['pilot-a'] * 3)

    def test_sync_error_and_busy_are_retried_and_output_is_filtered(self):
        for outcome in [RuntimeError('synthetic-private-body'), {'status': 'error'}, {'status': 'busy'}]:
            stop, pending = threading.Event(), threading.Event()
            pending.set()

            def done(actor):
                stop.set()
                return {'status': 'ok', 'processed': 1, 'body': 'synthetic-private-body'}

            output = io.StringIO()
            with self.subTest(outcome=type(outcome).__name__), \
                 patch.object(idle, 'RETRY_SECONDS', 0), contextlib.redirect_stdout(output):
                with patch.object(idle, 'sync_user') as sync:
                    def result(actor):
                        if sync.call_count == 1:
                            if isinstance(outcome, Exception):
                                raise outcome
                            return outcome
                        return done(actor)
                    sync.side_effect = result
                    idle.sync_pending('pilot-a', pending, stop)
                self.assertEqual(sync.call_count, 2)
                self.assertNotIn('synthetic-private', output.getvalue())

    def test_fallback_wait_is_fifteen_minutes_and_mailboxes_have_separate_queues(self):
        stop, pending = threading.Event(), MagicMock()
        other = threading.Event()

        def sync(actor):
            self.assertEqual(actor, 'pilot-b')
            self.assertFalse(other.is_set())
            stop.set()
            return {'status': 'ok', 'processed': 0}

        with patch.object(idle, 'sync_user', side_effect=sync), contextlib.redirect_stdout(io.StringIO()):
            idle.sync_pending('pilot-b', pending, stop)
        pending.wait.assert_called_once_with(900)

    def test_connector_reuses_private_credentials_checks_permission_and_requires_idle(self):
        env = {'WECOM_MAIL_USERNAME': 'a@example.test', 'WECOM_MAIL_APP_PASSWORD': 'synthetic-password'}
        box = MagicMock()
        box.has_capability.return_value = False
        with patch.object(idle, 'pilot_users', return_value=['pilot-a']), \
             patch.object(idle, 'authorize_mail', return_value='a@example.test') as authorize, \
             patch.object(idle, 'mail_environment', return_value=env), \
             patch.dict('sys.modules', {'imapclient': MagicMock(IMAPClient=MagicMock(return_value=box))}):
            box.__enter__.return_value = box
            with self.assertRaisesRegex(ValueError, 'IDLE'):
                with idle.open_idle('pilot-a'):
                    self.fail('IDLE capability was not checked')
            box.login.assert_called_once_with('a@example.test', 'synthetic-password')
            authorize.assert_called_once_with('pilot-a', 'read')
            box.__exit__.assert_called_once()
        with patch.object(idle, 'pilot_users', return_value=['pilot-a']), \
             patch.object(idle, 'mail_environment') as credential:
            with self.assertRaises(ValueError):
                with idle.open_idle('pilot-b'):
                    self.fail('unlisted user connected')
            credential.assert_not_called()

    def test_revoked_permission_does_not_read_credentials(self):
        with patch.object(idle, 'pilot_users', return_value=['pilot-a']), \
             patch.object(idle, 'authorize_mail', side_effect=ValueError('revoked')), \
             patch.object(idle, 'mail_environment') as credential:
            with self.assertRaisesRegex(ValueError, 'revoked'):
                with idle.open_idle('pilot-a'):
                    self.fail('revoked user connected')
            credential.assert_not_called()

    def test_two_folders_share_one_queue_per_user_but_users_never_share_a_queue(self):
        stop, calls = threading.Event(), []

        def thread(*, target, args, daemon):
            calls.append((target, args))
            return MagicMock()

        with patch.object(idle, 'account_configs', return_value={'pilot-a': {}, 'pilot-b': {}}), \
             patch.object(idle.threading, 'Thread', side_effect=thread):
            stop.set()
            idle.run(['pilot-a', 'pilot-b'], stop)
        self.assertEqual(len(calls), 6)
        self.assertIs(calls[0][1][1], calls[1][1][2])
        self.assertIs(calls[0][1][1], calls[2][1][2])
        self.assertIs(calls[3][1][1], calls[4][1][2])
        self.assertIsNot(calls[0][1][1], calls[3][1][1])

    def test_preview_does_not_connect_and_empty_apply_fails(self):
        from scripts import run_mail_idle as cli
        output = io.StringIO()
        # Simulate a configured server, while blocking every route to real workers.
        env = {'UTIDE_MAIL_PILOT_USERS': 'pilot-a', 'PYTHON_DOTENV_DISABLED': '1',
               'UTIDE_MAIL_ACCOUNTS_JSON': '{"pilot-a":{"address":"a@example.test","password_env":"PILOT_A_PASSWORD"}}'}
        with patch.dict(os.environ, env), \
             patch.dict('sys.modules', {'imapclient': MagicMock()}), \
             patch.object(cli.signal, 'signal') as signals, patch.object(cli, 'run') as run, \
             contextlib.redirect_stdout(io.StringIO()):
            with patch.object(cli, 'pilot_users', return_value=['pilot-a']), \
                 contextlib.redirect_stdout(output):
                self.assertEqual(cli.main([]), 0)
            self.assertEqual(json.loads(output.getvalue())['mode'], 'preview')
            with patch.object(cli, 'pilot_users', return_value=[]):
                self.assertEqual(cli.main(['--apply']), 1)
            run.assert_not_called()
            signals.assert_not_called()


if __name__ == '__main__':
    unittest.main()
