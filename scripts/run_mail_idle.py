"""Opt-in background mailbox watcher. No OpenClaw/model/SMTP calls."""
import argparse
import json
import signal
import threading

from dotenv import load_dotenv
from app.mail.idle import pilot_users, report, run


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Listen to bound mailboxes and sync into the configured database')
    args = parser.parse_args(argv)
    load_dotenv()
    try:
        users = pilot_users()
        if not args.apply:
            print(json.dumps({'mode': 'preview', 'users': users, 'action': 'IDLE + incremental sync; no messages sent'}))
            return 0
        if not users:
            raise ValueError('试验名单为空')
        from app.mail.sync_control import require_ready
        require_ready()
        from imapclient import IMAPClient  # Fail fast if the dedicated image was not built.
        stop = threading.Event()
        for name in (signal.SIGTERM, signal.SIGINT):
            signal.signal(name, lambda *_: stop.set())
        report('starting', '', users=len(users), folders_per_user=2, fallback_seconds=900)
        run(users, stop)
        return 0
    except Exception as error:
        report('startup_error', '', error_type=type(error).__name__)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

