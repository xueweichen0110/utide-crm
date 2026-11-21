"""Sync exactly one confirmed AI lead to the new sheet. Check by default."""
import argparse
import json

from app.screening.ai_lead_sync import run_one


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--actor', required=True)
    parser.add_argument('--id', required=True, type=int,
                        help='PG lead_screening_results.id, not screening_id text')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if args.id < 1:
        parser.error('--id must be a positive PG id')
    result = run_one(args.actor, args.id, apply=args.apply)
    print(json.dumps(result, ensure_ascii=False, default=str, indent=2))
    return 1 if result.get('state') in ('outcome_unknown',) else 0


if __name__ == '__main__':
    raise SystemExit(main())
