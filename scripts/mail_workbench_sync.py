"""Mail-only worker. --once performs one pass; default runs at the configured interval.

Launch only one scheduler owner per environment. A PG lock also rejects overlap.
This worker uses the API environment; it never enables sending or other CRM sync.
"""
import argparse
import json
import signal
import threading

from app.mail.workbench_sync import interval_seconds, run_once


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args()
    delay = interval_seconds()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    while not stop.is_set():
        try:
            result = run_once()
        except Exception as error:
            result = {'state': 'failed', 'error_type': type(error).__name__}
        print(json.dumps(result, ensure_ascii=False, default=str), flush=True)
        if args.once:
            return 1 if result['state'] in ('failed', 'completed_with_errors') else 0
        stop.wait(delay)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
