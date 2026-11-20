"""Explicit, owner-scoped SMTP submission. Draft editing stays in pilot.py."""
from datetime import datetime,timezone,timedelta
import hashlib
import json
import os
import re
import smtplib
import ssl
import uuid
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.db import get_connection
from app.access_control import load_principal
from app.mail.accounts import mail_environment
from app.mail.pilot import PilotService,build_message,RECIPIENT_RE


def smtp_receipt(response,environment):
    """Bounded untrusted provider text, never credentials or email addresses."""
    text=response.decode('utf-8',errors='replace') if isinstance(response,bytes) else str(response)
    for value in (environment.get('WECOM_MAIL_APP_PASSWORD'),environment.get('WECOM_MAIL_USERNAME')):
        if value:text=text.replace(value,'[redacted]')
    text=re.sub(r'[\w.+-]+@[\w.-]+','[email]',text)
    return ''.join(char if char.isprintable() else ' ' for char in text)[:512]


def submit_smtp(actor,raw,recipient,*,smtp_factory=None):
    """One envelope, one DATA attempt. Never retry an uncertain submission."""
    box=None;data_started=False
    try:
        env=mail_environment(actor)
        headers=BytesParser(policy=policy.default).parsebytes(raw,headersonly=True)
        addresses=lambda name:[value.lower() for _,value in getaddresses([str(v) for v in headers.get_all(name,[])])]
        if addresses('From')!=[env['WECOM_MAIL_USERNAME'].lower()] or addresses('To')!=[recipient.lower()]:
            raise ValueError('Mailbox binding changed or envelope mismatch')
        if any(headers.get_all(name,[]) for name in ('Cc','Bcc','Sender')):raise ValueError('Unexpected envelope')
        box=(smtp_factory or smtplib.SMTP_SSL)('smtp.exmail.qq.com',465,
            context=ssl.create_default_context(),timeout=25)
        box.login(env['WECOM_MAIL_USERNAME'],env['WECOM_MAIL_APP_PASSWORD'])
        code,response=box.mail(env['WECOM_MAIL_USERNAME'])
        if code!=250:return {'state':'failed','error_code':'smtp_sender_rejected',
                              'smtp_code':int(code),'smtp_response':smtp_receipt(response,env)}
        code,response=box.rcpt(recipient)
        if code not in (250,251):return {'state':'failed','error_code':'smtp_recipient_rejected',
                                       'smtp_code':int(code),'smtp_response':smtp_receipt(response,env)}
        data_started=True
        code,response=box.data(raw)
        return {'state':'accepted' if code==250 else 'failed','smtp_code':int(code),
                'smtp_response':smtp_receipt(response,env)}
    except smtplib.SMTPDataError as error:
        return {'state':'failed','error_code':'smtp_data_rejected','smtp_code':int(error.smtp_code),
                'smtp_response':smtp_receipt(error.smtp_error,env)}
    except Exception:
        return {'state':'outcome_unknown' if data_started else 'failed',
            'error_code':'smtp_outcome_unknown' if data_started else 'smtp_connection_or_auth_failed'}
    finally:
        if box:
            try:box.quit()
            except Exception:
                try:box.close()
                except Exception:pass


class SendAction(BaseModel):
    model_config=ConfigDict(extra='forbid')
    action:Literal['preview','send','status']
    draft_id:uuid.UUID|None=None
    send_id:uuid.UUID|None=None


class SendStore:
    def create(self,actor,address,draft_id,snapshot,expires_at=None):
        identifier=str(uuid.uuid4())
        with get_connection() as conn:
            conn.execute('''INSERT INTO mail_send_actions(id,actor_userid,mailbox,draft_id,snapshot,state,expires_at)
                VALUES(%s,%s,%s,%s,%s,'preview',%s)''',(identifier,actor,address,str(draft_id),Jsonb(snapshot),
                    expires_at or datetime.now(timezone.utc)+timedelta(minutes=10)))
        return identifier
    def get(self,actor,address,identifier):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM mail_send_actions WHERE id=%s AND actor_userid=%s AND mailbox=%s',
                (str(identifier),actor,address));row=cur.fetchone()
            if not row:raise HTTPException(404,'未找到本人发送任务')
            return dict(row)
    def submission_states(self,actor,address,ids):
        with get_connection() as conn:
            rows=conn.execute("SELECT draft_id,state FROM mail_send_actions WHERE actor_userid=%s AND mailbox=%s AND draft_id=ANY(%s::uuid[]) AND state<>'preview'",(actor,address,[str(value) for value in ids])).fetchall()
        return {str(row[0]):row[1] for row in rows}
    def summaries(self,actor,address,ids):
        # One bounded read; never load or return HTML for progress polling.
        samples=[str(value) for value in ids[:3]]
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""SELECT id,state,jsonb_build_object('payload',jsonb_build_object(
                'to',snapshot->'payload'->'to','subject',snapshot->'payload'->'subject',
                'attachments',COALESCE(snapshot->'payload'->'attachments','[]'::jsonb),
                'body',CASE WHEN id=ANY(%s::uuid[]) THEN snapshot->'payload'->'body' ELSE NULL END)) AS snapshot
                FROM mail_send_actions WHERE id=ANY(%s::uuid[]) AND actor_userid=%s AND mailbox=%s""",
                (samples,[str(value) for value in ids],actor,address))
            rows={str(row['id']):dict(row) for row in cur.fetchall()}
        if set(rows)!=set(str(value) for value in ids):raise HTTPException(404,'发送记录缺失或归属不匹配')
        return [rows[str(value)] for value in ids]
    def claim(self,actor,address,identifier,grant_key,batch_scope=None):
        # All previews of one draft serialize before checking the irreversible ledger.
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            if batch_scope:
                cur.execute('''SELECT id FROM mail_send_batches WHERE id=%s AND actor_userid=%s AND mailbox=%s
                    AND state='running' AND approval_hash=%s AND deadline>NOW()
                    AND items @> %s FOR UPDATE''',(batch_scope['id'],actor,address,batch_scope['approval_hash'],
                        Jsonb([{'send_id':str(identifier)}])))
                if not cur.fetchone():return False
            cur.execute('SELECT * FROM mail_send_actions WHERE id=%s AND actor_userid=%s AND mailbox=%s',
                (str(identifier),actor,address));row=cur.fetchone()
            if not row:return False
            cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',
                (f'mail-send:{actor}:{address}:{row["draft_id"]}',))
            cur.execute('SELECT state,result FROM mail_pilot_actions WHERE id=%s AND actor_userid=%s AND mailbox=%s',
                (row['draft_id'],actor,address))
            draft=cur.fetchone()
            if not draft or draft['state']!='draft_created':return False
            try:observation=json.loads(draft['result'] or '{}')
            except (ValueError,TypeError):observation={}
            if observation.get('mailbox_state') in ('cleanup_in_progress','cleanup_result_unknown'):return False
            if observation.get('mailbox_state')=='in_trash':
                try:
                    if row['created_at']<=datetime.fromisoformat(observation['checked_at']):return False
                except (ValueError,KeyError,TypeError):return False
            cur.execute('''SELECT 1 FROM mail_send_actions WHERE actor_userid=%s AND mailbox=%s
                AND (draft_id=%s OR grant_key=%s) AND state<>'preview' LIMIT 1''',
                (actor,address,row['draft_id'],grant_key))
            if cur.fetchone():return False
            cur.execute('''UPDATE mail_send_actions SET state='sending',grant_key=%s,updated_at=NOW()
                WHERE id=%s AND actor_userid=%s AND mailbox=%s AND state='preview' AND expires_at>NOW() RETURNING id''',
                (grant_key,str(identifier),actor,address))
            return bool(cur.fetchone())
    def finish(self,actor,address,identifier,result):
        with get_connection() as conn:
            changed=conn.execute('''UPDATE mail_send_actions SET state=%s,result=%s,updated_at=NOW()
                WHERE id=%s AND actor_userid=%s AND mailbox=%s AND state='sending' ''',
                (result['state'],Jsonb(result),str(identifier),actor,address))
            if changed.rowcount!=1:raise ValueError('发送结果记录异常')


class SendingService:
    def __init__(self,store=None,pilot=None,principal_loader=None,sender=None):
        self.store=store or SendStore();self.pilot=pilot or PilotService()
        self.principal_loader=principal_loader or load_principal;self.sender=sender or submit_smtp
    def snapshot(self,p,address,draft_id):
        old=self.pilot.store.draft(p,address,str(draft_id))
        snapshot=self.pilot.live_snapshot(p,address,old)
        payload=dict(snapshot['payload'])
        if not RECIPIENT_RE.fullmatch(payload['to']):raise ValueError('发送前必须补齐一个有效收件人')
        from app.mail.quality import quality_issues
        issues=quality_issues(payload)
        if issues:raise ValueError('发送前检查未通过：'+', '.join(issues))
        if snapshot.get('html_body') is not None:payload['_html_body']=snapshot['html_body']
        return {'payload':payload,'raw_hash':snapshot['raw_hash']}
    def handle(self,principal,request,grant=None,context=None):
        action=SendAction.model_validate(request)
        if os.getenv('UTIDE_MAIL_SEND_ENABLED')!='1':raise HTTPException(403,'邮件发送尚未由管理员启用；草稿功能不受影响')
        p=self.principal_loader(principal.userid)
        if not p or p.userid!=principal.userid:raise HTTPException(403,'发送身份已失效')
        address=self.pilot.authorize(p,'write' if action.action=='send' else 'read')
        if action.action=='preview':
            if not action.draft_id or action.send_id:raise ValueError('请指定一封本人草稿')
            snapshot=self.snapshot(p,address,action.draft_id)
            identifier=self.store.create(p.userid,address,action.draft_id,snapshot)
            result={'type':'result','state':'send_preview','send_id':identifier,'data':{k:snapshot['payload'][k] for k in ('to','subject','body')},
                'attachments':self.pilot.attachment_summary(snapshot['payload']) if snapshot['payload'].get('attachments') else [],
                'message':'发送预览，尚未发送。需要用户明确发送指令；授权仅限单封。'}
            if context and context.get('actor')==p.userid:
                from app.mail.auto_save import issue_mail_review
                result['review_token']=issue_mail_review(context,action.draft_id,snapshot)
            return result
        if not action.send_id or action.draft_id:raise ValueError('请指定本人发送任务')
        row=self.store.get(p.userid,address,action.send_id)
        if action.action=='status':return self.result(row)
        if not grant or grant.get('intent')!='send' or grant.get('actor')!=p.userid:
            raise HTTPException(403,'本次请求未取得有效发送授权，尚未发送。请先展示目标邮件的收件人、主题和正文，再请本人确认是否发送该封；不要重复提交、修改编号或改用其他通道。此提示不代表邮箱账号权限未开通。')
        if 'scope' in grant:
            expected={'draft_id':str(row['draft_id']),'raw_hash':row['snapshot']['raw_hash'],
                'subject_hash':hashlib.sha256(''.join(row['snapshot']['payload']['subject'].split()).encode()).hexdigest()}
            if grant['scope']!=expected:raise HTTPException(403,'发送授权与本次草稿或版本不一致；请核对原稿')
        else:
            # An unscoped write-and-send instruction may only use a draft saved
            # in this exact trusted inbound turn, never a historical draft.
            origin=self.pilot.store.draft(p,address,str(row['draft_id'])).get('payload',{}).get('_mail_origin')
            expected={k:grant.get(k) for k in ('session','task','iat')}
            if not all(expected.values()) or origin!=expected:
                raise HTTPException(403,'发送授权未绑定本次草稿；请先内部读取核对目标草稿')
        grant_key=hashlib.sha256((grant['session']+'\n'+grant['jti']).encode()).hexdigest()
        return self.execute_prepared(p,address,row,grant_key)

    def execute_prepared(self,p,address,row,grant_key,batch_scope=None):
        # Internal shared executor: callers must hold durable single/batch authorization.
        if row['actor_userid']!=p.userid or row['mailbox']!=address:raise HTTPException(403,'发送记录归属不匹配')
        send_id=row['id']
        if row['state']!='preview':return self.result(row)
        if row['expires_at']<=datetime.now(timezone.utc):raise ValueError('发送预览已过期，请重新核对')
        current=self.snapshot(p,address,row['draft_id'])
        if current!=row['snapshot']:raise ValueError('邮箱草稿已变化，请重新预览；未发送')
        # Reading the live draft can block on IMAP. Do not reuse authorization
        # from before that read for either single or batch SMTP submission.
        if os.getenv('UTIDE_MAIL_SEND_ENABLED')!='1':
            raise HTTPException(403,'核对草稿期间邮件发送已关闭，本封尚未发送；请联系管理员确认开关后重新预览。')
        fresh=self.principal_loader(p.userid)
        if not fresh or fresh.userid!=p.userid:
            raise HTTPException(403,'核对草稿期间发送身份已失效，本封尚未发送；请联系管理员核实账号后重新预览。')
        if self.pilot.authorize(fresh,'write')!=address:
            raise HTTPException(403,'核对草稿期间本人邮箱绑定已变化，本封尚未发送；请核实邮箱绑定后重新预览。')
        raw=build_message(address,row['draft_id'],current['payload']).as_bytes()
        claimed=self.store.claim(p.userid,address,send_id,grant_key,batch_scope=batch_scope) if batch_scope else self.store.claim(p.userid,address,send_id,grant_key)
        if not claimed:
            return {'type':'error','state':'send_blocked','message':'草稿或发送授权已使用、任务过期或正在执行；请查状态，不重复发送。'}
        attempted_at=datetime.now(timezone.utc).isoformat()
        try:result=self.sender(p.userid,raw,current['payload']['to'])
        except Exception:result={'state':'outcome_unknown','error_code':'send_adapter_interrupted'}
        # Persist with the existing result JSON and ownership checks; no new ledger.
        message=BytesParser(policy=policy.default).parsebytes(raw,headersonly=True)
        result=dict(result,message_id=str(message.get('Message-ID','')),
                    envelope_from=address,envelope_to=current['payload']['to'],
                    attempt_started_at=attempted_at,
                    delivery_state='unconfirmed' if result['state'] in ('accepted','outcome_unknown') else 'not_submitted',
                    draft_cleanup='not_requested')
        if result['state']=='accepted':result['submitted_at']=datetime.now(timezone.utc).isoformat()
        try:self.store.finish(p.userid,address,send_id,result)
        except Exception:
            return {'type':'error','state':'outcome_unknown','send_id':str(send_id),
                'message':'发送结果登记中断，请核对发件记录；禁止重发。'}
        row.update(state=result['state'],result=result)
        return self.result(row)
    @staticmethod
    def result(row):
        state=row['state']
        text={'preview':'尚未发送。','sending':'发送执行中或执行曾中断，请核对；不要重发。',
            'accepted':'邮件已提交发件服务器，实际送达待确认。草稿未自动清理，请勿再次发送；可凭Message-ID和提交时间查询投递记录。',
            'failed':'发送未成功；不自动重试，请核对错误后处理。',
            'outcome_unknown':'发送结果不明，请核对发件记录；禁止自动重发。'}[state]
        return {'type':'result','state':state,'send_id':str(row['id']),'message':text,
            'result':row.get('result') or {}}
