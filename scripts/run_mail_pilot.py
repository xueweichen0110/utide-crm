"""Run only opted-in mailbox syncs; no SMTP, CRM webhook, intelligence or bot receiver."""
import argparse
import json
from dotenv import load_dotenv


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true', help='Explicitly access configured mailboxes and update the database')
    args = parser.parse_args()
    load_dotenv()
    from app.mail.pilot import pilot_users
    users = pilot_users()
    if not args.apply:
        print(json.dumps({'mode':'preview','users':users,'action':'sync-only; no messages sent'}))
        return
    from app.mail.sync import sync_user
    results = {}
    for actor in users:
        try: results[actor] = sync_user(actor)
        except Exception: results[actor] = {'status':'error'}
    print(json.dumps(results, ensure_ascii=False))
    if any(r['status']=='error' for r in results.values()):
        raise SystemExit(1)


if __name__ == '__main__': main()
