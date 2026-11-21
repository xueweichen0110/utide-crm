"""Dedicated mail-table webhook worker; check by default, explicit apply required."""
import argparse
import json
import signal
import threading
from app.mail.webhook_sync import run_once
from app.mail.workbench_sync import interval_seconds

def main():
    p=argparse.ArgumentParser(description=__doc__)
    modes=p.add_mutually_exclusive_group()
    modes.add_argument('--check',action='store_true')
    modes.add_argument('--once',action='store_true')
    modes.add_argument('--loop',action='store_true')
    p.add_argument('--apply',action='store_true')
    p.add_argument('--actor',help='Trusted operator: constrain to one already-authorized actor')
    p.add_argument('--ids',help='Comma-separated PG interaction IDs; at most 20 for initial acceptance')
    args=p.parse_args()
    if args.apply and not (args.once or args.loop):p.error('--apply requires --once or --loop')
    if args.loop and not args.apply:p.error('--loop requires --apply')
    ids=None
    if args.ids:
        try:
            ids=sorted({int(x) for x in args.ids.split(',')})
            if not ids or len(ids)>20 or min(ids)<1:raise ValueError()
        except ValueError:p.error('--ids requires 1..20 positive PG interaction IDs')
    if args.apply and args.once and (not ids or not args.actor):
        p.error('Initial --once --apply requires explicit --actor and --ids; no unbounded first write')
    stop=threading.Event()
    signal.signal(signal.SIGTERM,lambda *_:stop.set())
    signal.signal(signal.SIGINT,lambda *_:stop.set())
    while not stop.is_set():
        try:result=run_once(apply=args.apply,actor=args.actor,ids=ids)
        except Exception as error:result={'state':'failed','error_type':type(error).__name__}
        print(json.dumps(result,ensure_ascii=False),flush=True)
        if not args.loop:return 1 if result['state'] in ('failed','completed_with_errors') else 0
        stop.wait(interval_seconds())
    return 0
if __name__=='__main__':raise SystemExit(main())
