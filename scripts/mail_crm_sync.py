"""Explicit existing-mail projection entry. Preview never writes CRM."""
import argparse,json
from app.mail.crm_projection import WeComMailSink,sync_mail_crm


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--actor',required=True);p.add_argument('--apply',action='store_true')
    p.add_argument('--requeue',default='',help='仅重排本人 needs_review 邮件，逗号分隔编号；需同时提供 --apply')
    a=p.parse_args()
    if a.requeue:
        if not a.apply:
            print(json.dumps({'state':'preview_only','requeue_requested':a.requeue,'crm_write':False,
                              'message':'重排会写回本机PG状态；确认后加 --apply。'}));return
        from app.access_control import load_principal
        from app.mail.accounts import authorize_mail
        from app.mail.crm_projection import ProjectionRepository
        try:
            ids=[int(value.strip()) for value in a.requeue.split(',') if value.strip()]
        except ValueError:
            ids=[]
        if not ids:
            print(json.dumps({'state':'invalid_request','message':'--requeue 需要1至100个正整数邮件编号，逗号分隔。'}));return
        principal=load_principal(a.actor)
        mailbox=authorize_mail(a.actor,'read',principal)
        changed=ProjectionRepository.requeue(a.actor,mailbox,ids)
        print(json.dumps({'state':'requeued','mail_ids':changed,'mailbox':mailbox,
                          'message':'仅重排本人该邮箱中状态为 needs_review 的邮件；未重排的编号不符条件。'}));return
    if not a.apply:
        sink=WeComMailSink()
        print(json.dumps({'state':'configuration_checked','fields':len(sink.fields),'body_parts':len(sink.body_fields),'crm_write':False}));return
    print(json.dumps(sync_mail_crm(a.actor)))
if __name__=='__main__':main()
