"""Synthetic test-only CRM/mail fixture. Preview first; never SMTP or CRM HTTP."""
import argparse,hashlib,json,uuid
from datetime import datetime,timezone,timedelta
from pathlib import Path
from app.db import get_connection
from app.mail.accounts import authorize_mail
from app.mail.pilot import RECIPIENT_RE

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--actor',required=True);p.add_argument('--recipient',required=True)
    p.add_argument('--apply',action='store_true');a=p.parse_args()
    if not RECIPIENT_RE.fullmatch(a.recipient):raise SystemExit('Invalid test recipient')
    mailbox=authorize_mail(a.actor,'read')
    with get_connection() as conn:
        if conn.execute('SELECT current_database()').fetchone()[0]!='utide_test':raise SystemExit('Only utide_test is allowed')
        for name in ('agent_users','leads','lead_contacts','customer_email_interactions','user_resource_permissions'):
            if not conn.execute('SELECT to_regclass(%s)',(name,)).fetchone()[0]:raise SystemExit('Missing prerequisite: '+name)
        user=conn.execute('SELECT crm_salesperson_userid,is_active FROM agent_users WHERE wecom_userid=%s FOR UPDATE',(a.actor,)).fetchone()
        if not user or not user[1]:raise SystemExit('An existing active TEST actor is required')
        if user[0] and user[0]!=a.actor:raise SystemExit('Existing sales mapping differs; stopped without changing it')
        if not a.apply:
            print(json.dumps({'database':'utide_test','state':'preview','creates':'one synthetic lead/contact and three mail facts',
                'sales_mapping':'test actor maps to self','sends_mail':False,'calls_crm':False}));return
        run=uuid.uuid4().hex;name='UTIDE SYNTHETIC '+run[:8]
        conn.execute('UPDATE agent_users SET crm_salesperson_userid=%s WHERE wecom_userid=%s',(a.actor,a.actor))
        for resource,scope in [('crm','read_own'),('crm','write_own'),('mail:crm-sync','write_own')]:
            conn.execute('INSERT INTO user_resource_permissions(wecom_userid,resource,scope) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING',(a.actor,resource,scope))
        lead=conn.execute('''INSERT INTO leads(company_name,name_key,source,salesperson_userid,created_by)
            VALUES(%s,%s,%s,%s,%s) RETURNING id''',(name,name.casefold(),'synthetic-mail-e2e:'+run,a.actor,a.actor)).fetchone()[0]
        conn.execute('INSERT INTO lead_contacts(lead_id,contact_name,email,source) VALUES(%s,%s,%s,%s)',(lead,'Synthetic Test Contact',a.recipient,'synthetic-mail-e2e:'+run))
        ids=[];sent=f'synthetic-{run}@example.invalid';now=datetime.now(timezone.utc)
        for index,(direction,event,mid,refs) in enumerate([('outbound','sent',sent,[]),('inbound','reply_unreviewed','reply-'+sent,[sent]),('inbound','auto_reply','auto-'+sent,[sent])]):
            row=conn.execute('''INSERT INTO customer_email_interactions(actor_userid,mailbox,message_id,logical_key,direction,
                sender_email,recipient_emails,subject,body_text,sent_at,received_at,event_kind,ingest_mode,business_lead_id,refs,raw_data)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'backfill',%s,%s::jsonb,%s::jsonb) RETURNING id''',
                (a.actor,mailbox,mid,hashlib.sha256(mid.encode()).hexdigest(),direction,mailbox if direction=='outbound' else a.recipient,
                 [a.recipient] if direction=='outbound' else [mailbox],'[SYNTHETIC] '+event,'Synthetic fixture only. No real email was sent.',
                 now if direction=='outbound' else None,now+timedelta(minutes=index) if direction=='inbound' else None,event,lead,
                 json.dumps(refs),json.dumps({'synthetic_run':run,'mail_classification':'business'}))).fetchone()[0]
            ids.append(row)
    record={'database':'utide_test','run':run,'lead_id':lead,'mail_ids':ids,'sends_mail':False,'calls_crm':False}
    directory=Path('/app/.private/test_seeds');directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    (directory/(run+'.json')).write_text(json.dumps(record))
    print(json.dumps(record))

if __name__=='__main__':main()
