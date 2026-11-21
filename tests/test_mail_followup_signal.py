import os
import unittest
from threading import Event
from unittest.mock import MagicMock, patch

from psycopg import OperationalError

from app.mail import followup_signal as signal


class FollowupWakeTests(unittest.TestCase):
    def test_notification_is_optional_and_uses_the_ingestion_transaction(self):
        conn = MagicMock()
        with patch.dict(os.environ, {}, clear=True):
            signal.signal_new_mail(conn)
        conn.cursor.assert_not_called()
        with patch.dict(os.environ, {'UTIDE_MAIL_FOLLOWUP_WAKEUP_ENABLED': '1'}):
            signal.signal_new_mail(conn)
        cur = conn.cursor.return_value.__enter__.return_value
        cur.execute.assert_called_once_with('SELECT pg_notify(%s, %s)', (signal.CHANNEL, ''))
        conn.commit.assert_not_called()

    def test_listener_wakes_worker_and_closes_connection(self):
        conn = MagicMock()
        conn.notifies.return_value = (item for item in [object()])
        with patch.dict(os.environ, {'UTIDE_MAIL_FOLLOWUP_WAKEUP_ENABLED': '1'}), \
                patch.object(signal, 'get_connection', return_value=conn):
            with signal.wake_listener() as listener:
                self.assertIs(listener, conn)
                self.assertTrue(conn.autocommit)
                signal.wait_for_wakeup(listener, Event(), 300)
        conn.execute.assert_called_once_with('LISTEN ' + signal.CHANNEL)
        conn.close.assert_called_once()

    def test_listener_connection_failure_falls_back_to_poll_delay(self):
        with patch.dict(os.environ, {'UTIDE_MAIL_FOLLOWUP_WAKEUP_ENABLED': '1'}), \
                patch.object(signal, 'get_connection', side_effect=OperationalError), \
                self.assertLogs(signal.LOG, level='WARNING'):
            with signal.wake_listener() as listener:
                stop = MagicMock()
                signal.wait_for_wakeup(listener, stop, 300)
        stop.wait.assert_called_once_with(300)
