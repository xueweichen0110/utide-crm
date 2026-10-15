"""Default is a read-only, one-facility preview. No emails or AI screening."""
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
import json
import os
from dotenv import load_dotenv
from app.db import get_connection
from app.sync_engine import sync_fda_503b_leads
from app.fda_lead_linking import LinkValidationError
from app.wecom_client import WeComReadError


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--limit', type=int, default=1)
    group.add_argument('--all', action='store_true')
    parser.add_argument('--facility-id', type=int)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    def required(name):
        value = os.getenv(name)
        if not value:
            raise LinkValidationError('Missing configuration: ' + name)
        return value
    try:
        common = {'corp_id': required('WECOM_CORP_ID'),
                  'corp_secret': required('WECOM_SMARTSHEET_CORP_SECRET')}
        config = {
            'leads': {**common, 'doc_id': required('WECOM_LEAD_SCREENING_DOC_ID'),
                      'sheet_id': required('WECOM_LEAD_SCREENING_SHEET_ID')},
            'fda': {**common, 'doc_id': required('WECOM_FDA_503B_DOC_ID'),
                    'sheet_id': required('WECOM_FDA_503B_SHEET_ID')},
            'lead_webhook': required('WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL'),
            'fda_webhook': required('WECOM_FDA_503B_WEBHOOK_URL'),
        }
        with get_connection() as conn:
            report = sync_fda_503b_leads(conn, config=config, limit=None if args.all else args.limit,
                                       facility_id=args.facility_id, apply=args.apply)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1 if any(r['action'] == 'blocked' for r in report) else 0
    except Exception as exc:
        print(str(exc) if isinstance(exc, (LinkValidationError, WeComReadError)) else 'Failed: ' + type(exc).__name__ + ' (details suppressed to protect credentials)')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
