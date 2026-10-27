"""Trusted administrator only: rollout initialization, explicit history import, status."""
import argparse
import os


def prepare(expected_database):
    from app.db import get_connection
    from app.mail.accounts import account_configs
    from app.mail.pilot import pilot_users
    from app.mail.sync_control import READY,require_ready
    if READY.exists():
        require_ready()
        print('实时范围已初始化，未重复重置断点。')
        return
    configs=account_configs()
    users=pilot_users()
    with get_connection() as conn,conn.cursor() as cur:
        cur.execute('SELECT current_database()')
        if cur.fetchone()[0]!=expected_database:
            raise ValueError('数据库与指定环境不一致，停止。')
        cur.execute("SELECT 1 FROM pg_constraint WHERE conrelid='public.customer_email_interactions'::regclass AND conname='customer_email_interactions_message_id_key'")
        if cur.fetchone():
            raise ValueError('仍有Message-ID全局唯一约束，请先按本包022迁移核对并处理。')
        cur.execute("""SELECT i.indisunique AND i.indisvalid AND i.indisready
            AND i.indpred IS NULL AND i.indexprs IS NULL,
            ARRAY(SELECT pg_get_indexdef(i.indexrelid,n,TRUE) FROM generate_series(1,i.indnkeyatts) AS n)
            FROM pg_index i WHERE i.indexrelid=to_regclass('public.cei_pilot_uid_key')
            AND i.indrelid='public.customer_email_interactions'::regclass""")
        index=cur.fetchone()
        if not index or not index[0] or list(index[1])!=['actor_userid','mailbox','folder','uidvalidity','uid']:
            raise ValueError('缺少有效的邮箱UID联合唯一索引，停止。')
        for actor in sorted(users,key=lambda a:configs[a]['address']):
            mailbox=configs[actor]['address']
            cur.execute('SELECT pg_try_advisory_xact_lock(hashtext(%s))',('mail-sync:'+mailbox,))
            if not cur.fetchone()[0]: raise ValueError('同步正在执行，请先停止监听后初始化。')
            cur.execute('''UPDATE mail_pilot_sync SET since_date=NULL,uidvalidity=NULL,last_uid=0,
                backfill=FALSE,requested=FALSE,last_error=NULL
                WHERE actor_userid=%s AND mailbox=%s''',(actor,mailbox))
        conn.commit()
    READY.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd=os.open(READY,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w',encoding='ascii') as stream: stream.write('future-v1\n')
    print('实时范围已初始化。保留已入库邮件；停止旧自动回填，首次连接从当前UID建立新起点。')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['prepare','history','status'])
    parser.add_argument('--userid')
    parser.add_argument('--days',type=int,choices=[0,30,90,365],default=30)
    parser.add_argument('--expected-database',choices=['utide_crm','utide_test'],default='utide_crm')
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args(argv)
    if args.action!='status' and not args.apply:
        print('仅预览，未修改。加--apply才执行；历史默认30天，不自动发送邮件。')
        return 0
    try:
        if args.action=='prepare':
            prepare(args.expected_database)
            return 0
        if not args.userid: parser.error('history/status需要--userid')
        from app.access_control import load_principal
        from app.mail.pilot import PilotService
        from app.mail.store import MailStore
        from app.mail.accounts import account_configs
        principal=load_principal(args.userid)
        mailbox=PilotService().authorize(principal,'read')
        if args.action=='history':
            from app.mail.sync_control import require_ready
            require_ready()
            config=account_configs()[args.userid]
            MailStore().request_sync(principal,mailbox,['INBOX',config.get('sent_folder','Sent Messages')],args.days,expected_database=args.expected_database)
            print(f'已登记{args.userid}的明确历史导入任务，范围{args.days}天（0表示全部），由监听服务分批执行。')
        else:
            print(MailStore().status(principal,mailbox))
        return 0
    except ValueError as error:
        print(str(error))
        return 1
    except Exception as error:
        print('操作未完成；错误类型：'+type(error).__name__+'。未输出凭据或邮件内容。')
        return 1


if __name__=='__main__': raise SystemExit(main())
