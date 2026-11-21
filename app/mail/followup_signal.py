"""Optional PostgreSQL wake hint. Periodic worker scans recover missed hints."""

from contextlib import closing, contextmanager
import logging
import os
from time import monotonic

from psycopg import Error

from app.db import get_connection


CHANNEL = 'utide_mail_followup_wakeup'
LOG = logging.getLogger(__name__)


def signal_new_mail(conn):
    """Publish only after the caller's mail batch commits."""
    if os.getenv('UTIDE_MAIL_FOLLOWUP_WAKEUP_ENABLED') == '1':
        with conn.cursor() as cur:
            cur.execute('SELECT pg_notify(%s, %s)', (CHANNEL, ''))


@contextmanager
def wake_listener():
    """Establish the subscription before the caller's catch-up scan."""
    conn = None
    try:
        if os.getenv('UTIDE_MAIL_FOLLOWUP_WAKEUP_ENABLED') == '1':
            try:
                conn = get_connection()
                conn.autocommit = True
                conn.execute('LISTEN ' + CHANNEL)
            except Error:
                LOG.warning('Mail follow-up wake listener unavailable; using periodic scans')
                if conn is not None:
                    conn.close()
                conn = None
        yield conn
    finally:
        if conn is not None:
            conn.close()


def wait_for_wakeup(listener, stop, seconds):
    if listener is None:
        stop.wait(seconds)
        return
    deadline = monotonic() + seconds
    while not stop.is_set():
        remaining = deadline - monotonic()
        if remaining <= 0:
            return
        try:
            with closing(listener.notifies(timeout=min(remaining, 1), stop_after=1)) as events:
                if next(events, None) is not None:
                    return
        except Error:
            LOG.warning('Mail follow-up wake listener disconnected; using periodic scans')
            stop.wait(max(0, deadline - monotonic()))
            return
