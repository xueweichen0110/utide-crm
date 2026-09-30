"""Authorized admin mailbox worker; subprocess-only env isolation."""
import argparse
import os
from dotenv import load_dotenv
from app.agent.mail_accounts import mail_environment
from app.agent.service import AgentRepository


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--user', required=True)
    parser.add_argument('--action', choices=['drafts', 'monitor'], required=True)
    parser.add_argument('--ids')
    args = parser.parse_args()
    load_dotenv()
    from app.agent.mail_accounts import authorize_mail
    from app.access_control import load_principal
    principal = load_principal(args.user)
    authorize_mail(args.user, 'read' if args.action == 'monitor' else 'write', principal)
    principal.require('ai_crm', 'write' if args.action == 'monitor' else 'read')
    config = mail_environment(args.user)
    os.environ.update(config)  # Worker process only; API process env is untouched.
    if args.action == 'monitor':
        from scripts.monitor_wecom_email_replies import main as monitor
        print(f"扫描邮箱：{config.get('WECOM_MAIL_USERNAME')}；下方客户回复率是CRM全局统计，不是个人邮箱回复率。")
        monitor()
    else:
        if not args.ids:
            raise RuntimeError('请指定线索编号。')
        import sys
        sys.argv = ['create_wecom_mail_drafts.py', '--ids', args.ids, '--apply']
        from scripts.create_wecom_mail_drafts import main as drafts
        drafts()


if __name__ == '__main__':
    main()
