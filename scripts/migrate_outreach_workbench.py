"""Run only the additive, transaction-wrapped outreach migration. Default: preview."""
import argparse
from pathlib import Path
from app.db import get_connection


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    sql = (Path(__file__).resolve().parents[1] / 'sql/013_add_outreach_workbench.sql').read_text()
    if not args.apply:
        print(sql)
        print('Preview only. Add --apply to migrate; no email or WeCom calls.')
        return
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()
    print('Migration 013 completed. Existing customer data preserved.')


if __name__ == '__main__':
    main()
