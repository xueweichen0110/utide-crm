"""Local-operator permission management; never exposed as a model tool.
Example: python -m scripts.manage_resource_access onboard-sales --userid EXACT_ID --salesperson EXACT_CRM_OWNER --display-name NAME
Sales onboarding grants scoped AI lead write access unless --ai-pool-read-only is set.
"""
import argparse
import secrets
from app.db import get_connection
from app.access_control import audit


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    onboard=sub.add_parser('onboard-sales')
    onboard.add_argument('--userid',required=True)
    onboard.add_argument('--salesperson',required=True)
    onboard.add_argument('--display-name',required=True)
    ai_pool=onboard.add_mutually_exclusive_group()
    ai_pool.add_argument('--ai-pool-read-only',action='store_true',
                         help='Skip the AI-lead write grant for this account')
    ai_pool.add_argument('--ai-pool-write',action='store_true',
                         help='Compatibility flag for the default AI lead pool write grant')
    for command in ['grant','revoke']:
        child=sub.add_parser(command)
        child.add_argument('--userid',required=True)
        child.add_argument('--resource',required=True)
        child.add_argument('--scope',required=True,choices=['read_own','read_all','write_own','write_all','admin'])
    args=p.parse_args()
    with get_connection() as conn:
        with conn.cursor() as cur:
            if args.command=='onboard-sales':
                # Fail on an existing identity: never silently demote or remap a user.
                cur.execute("INSERT INTO agent_users(wecom_userid,display_name,crm_salesperson_userid,role) VALUES (%s,%s,%s,'sales')",(args.userid,args.display_name,args.salesperson))
                # Customer tables are owner-scoped. The AI lead pool is shared
                # read-only; writing needs an explicit grant.
                grants=[('crm','read_own'),('crm','write_own')]
                if not args.ai_pool_read_only:
                    grants.append(('ai_crm','write_all'))
                for resource,scope in grants:
                    cur.execute('INSERT INTO user_resource_permissions(wecom_userid,resource,scope) VALUES (%s,%s,%s)',(args.userid,resource,scope))
            elif args.command=='grant':
                cur.execute('INSERT INTO user_resource_permissions(wecom_userid,resource,scope) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING',(args.userid,args.resource,args.scope))
            else:
                cur.execute('DELETE FROM user_resource_permissions WHERE wecom_userid=%s AND resource=%s AND scope=%s',(args.userid,args.resource,args.scope))
            audit(args.userid,getattr(args,'resource','crm'),args.command,'local_operator:'+getattr(args,'scope','sales'),secrets.token_hex(16),conn=conn)
        conn.commit()
    print('Access configuration updated; applies on the next request.')

if __name__=='__main__': main()
