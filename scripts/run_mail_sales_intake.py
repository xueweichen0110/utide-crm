"""Read PG and preview sales-mail decisions; --apply explicitly permits CRM writes."""
import argparse,json
from app.mail.sales_intake import sync_sales_mail

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--actor',required=True)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--status',action='store_true')
    parser.add_argument('--retry-ids',help='comma-separated IDs already corrected by an operator; requires --apply')
    args=parser.parse_args()
    if args.status and args.apply:parser.error('status is read-only; do not combine with apply')
    if args.retry_ids and (not args.apply or args.status):parser.error('retry-ids requires apply and cannot combine with status')
    try:ids=[int(value) for value in args.retry_ids.split(',')] if args.retry_ids else None
    except ValueError:parser.error('retry-ids must contain integer mail IDs')
    print(json.dumps(sync_sales_mail(args.actor,dry_run=not args.apply,status=args.status,retry_ids=ids),ensure_ascii=False))

if __name__=='__main__':main()
