"""Freeze, sample-review, explicitly approve, then submit a serial background queue."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone,timedelta
import hashlib
import json
import logging
import os
import re
import time
import uuid
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field
from app.mail.sending import SendingService
from app.mail.send_batch_store import SendBatchStore
from app.mail.batch_store import BatchStore
from app.mail.pilot import RECIPIENT_RE,read_draft_snapshot
from app.mail.quality import quality_issues

POLICY='mail-send-quality-v2'
POOL=ThreadPoolExecutor(max_workers=1,thread_name_prefix='smtp-batches')
LOG=logging.getLogger(__name__)
def fingerprint(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
class BatchSendAction(BaseModel):
    model_config=ConfigDict(extra='forbid')
    action:Literal['batch_preview','batch_approve','batch_status','batch_cancel']
    batch_id:uuid.UUID|None=None
    draft_ids:list[uuid.UUID]=Field(default_factory=list,max_length=100)
    send_batch_id:uuid.UUID|None=None
    offset:int=Field(default=0,ge=0)
    limit:int=Field(default=5,ge=1,le=10)

class BatchSendingService:
    def __init__(self,store=None,sending=None,source=None,executor=None,sleeper=None):
        self.store=store or SendBatchStore();self.sending=sending or SendingService()
        self.source=source or BatchStore();self.executor=executor or POOL;self.sleep=sleeper or time.sleep
    def fresh(self,actor,address=None):
        p=self.sending.principal_loader(actor)
        if not p or p.userid!=actor:raise HTTPException(403,'发送身份失效')
        actual=self.sending.pilot.authorize(p,'write')
        if address and actual!=address:raise HTTPException(403,'邮箱绑定已变化')
        return p,actual
    def source_targets(self,actor,address,source):
        batch=self.source.get(actor,address,str(source))
        if batch['state'] in ('generating','saving'):raise ValueError('来源批次正在处理')
        rows=[row for row in batch['items'] if row['state']=='draft_created' and row.get('action_id')]
        if len(rows)>100:raise ValueError('本批超过100封，请拆分并分别审核')
        links=self.sending.pilot.store.draft_links(actor,address,[row['action_id'] for row in rows])
        targets=[]
        for row in rows:
            leaf=links.get(str(row['action_id']))
            if not leaf or leaf['state']!='draft_created' or not leaf.get('id'):raise ValueError('来源草稿链不唯一或结果不明')
            targets.append({'draft_id':str(leaf['id']),'source_id':row['id'],'source_version':row['version'],
                'source_action':str(row['action_id']),'expected_to':(row.get('input') or {}).get('email','')})
        return targets
    def collect(self,p,address,targets):
        ids=[item['draft_id'] for item in targets]
        if not ids or len(ids)!=len(set(ids)):raise ValueError('草稿列表为空或重复')
        submitted=self.sending.store.submission_states(p.userid,address,ids)
        owned=self.store.drafts(p.userid,address,ids)
        if set(owned)!=set(ids):raise HTTPException(404,'部分草稿不属于本人邮箱')
        snapshots=[];seen=set();box=None
        try:
            box,folder=self.sending.pilot.connector(p.userid)
            for target in targets:
                old=owned[target['draft_id']]
                if old['state']!='draft_created':raise ValueError('草稿不可发送或已被替换')
                live=read_draft_snapshot(box,folder,old)
                payload=dict(live['payload'])
                if live.get('html_body') is not None:payload['_html_body']=live['html_body']
                issues=quality_issues(payload,target.get('expected_to'))
                if target['draft_id'] in submitted:issues.append('already_submitted_'+submitted[target['draft_id']])
                recipient=payload['to'].strip().casefold()
                message_key=(recipient,fingerprint({k:payload.get(k,'') for k in ('subject','body','_html_body')}))
                if message_key in seen:issues.append('duplicate_message')
                seen.add(message_key)
                snapshots.append((target,{'payload':payload,'raw_hash':live['raw_hash']},issues))
        finally:
            if box:
                try:box.logout()
                except Exception:pass
        return snapshots
    def preview(self,p,address,action,context):
        if bool(action.batch_id)==bool(action.draft_ids):raise ValueError('仅选来源批次或本人草稿列表之一')
        if action.send_batch_id:raise ValueError('预览不能混用发送任务编号')
        targets=self.source_targets(p.userid,address,action.batch_id) if action.batch_id else [{'draft_id':str(value)} for value in action.draft_ids]
        snapshots=self.collect(p,address,targets)
        key=fingerprint({'policy':POLICY,'source':str(action.batch_id or ''),
            'items':[(target,snapshot['raw_hash'],issues) for target,snapshot,issues in snapshots]})
        existing=self.store.find(p.userid,address,key)
        if existing:return self.status(p.userid,address,existing,0,5,context)
        items=[]
        expiry=datetime.now(timezone.utc)+timedelta(minutes=30)
        for target,snapshot,issues in snapshots:
            sid=self.sending.store.create(p.userid,address,target['draft_id'],snapshot,expires_at=expiry)
            items.append(dict(target,send_id=sid,snapshot_hash=fingerprint(snapshot),issues=issues))
        digest=fingerprint({'policy':POLICY,'mailbox':address,'source':str(action.batch_id or ''),'items':items})
        row=self.store.create(p.userid,address,key,digest,POLICY,str(action.batch_id) if action.batch_id else None,
            items,'blocked' if any(item['issues'] for item in items) else 'review')
        return self.status(p.userid,address,row,0,5,context)
    def handle(self,principal,request,grant=None,context=None):
        action=BatchSendAction.model_validate(request)
        if os.getenv('UTIDE_MAIL_SEND_ENABLED')!='1':raise HTTPException(403,'邮件发送尚未启用')
        p,address=self.fresh(principal.userid)
        if action.action=='batch_preview':return self.preview(p,address,action,context)
        if not action.send_batch_id or action.batch_id or action.draft_ids:raise ValueError('请指定本人批量发送任务')
        row=self.store.get(p.userid,address,action.send_batch_id)
        if action.action=='batch_cancel':
            self.store.cancel(p.userid,address,action.send_batch_id)
            return self.status(p.userid,address,self.store.get(p.userid,address,action.send_batch_id),action.offset,action.limit,None)
        if action.action=='batch_status':
            self.store.recover_status(p.userid,address,action.send_batch_id)
            return self.status(p.userid,address,self.store.get(p.userid,address,action.send_batch_id),action.offset,action.limit,context)
        scope=(grant or {}).get('scope',{})
        if not grant or grant.get('intent')!='batch_send' or grant.get('actor')!=p.userid or scope!={'send_batch_id':str(row['id']),'approval_hash':row['approval_hash']}:
            raise HTTPException(403,'缺少本批已审核版本的明确发送授权')
        if row['policy_version']!=POLICY or any(item['issues'] for item in row['items']):raise ValueError('质量检查或版本不通过')
        if row['state']=='review':
            self.check_source(p.userid,address,row)
            current=self.collect(p,address,row['items'])
            if any(issues or fingerprint(snapshot)!=item['snapshot_hash'] for item,snapshot,issues in current):
                raise ValueError('审核后部分草稿变化或质量不通过，请重新预览')
            if grant.get('exp',float('inf'))<=int(time.time()*1000):raise HTTPException(403,'发送授权已过期')
        key=fingerprint([grant['session'],grant['jti']])
        approved=self.store.approve(p.userid,address,row['id'],row['approval_hash'],key)
        if row['state']=='review' and approved['state']=='queued':
            try:
                self.executor.submit(self.run,p.userid,address,str(row['id']))
            except Exception as error:
                LOG.error('mail_batch_dispatch_unconfirmed batch_id=%s error_type=%s',
                          row['id'],type(error).__name__)
                return {'type':'result','state':approved['state'],
                        'send_batch_id':str(row['id']),'dispatch_state':'unconfirmed',
                        'message':'本批批准已保存，后台调度暂未确认；不能据此判断邮件已发送或未发送。不要重复提交批准，请用batch_status核对逐封状态，并提供任务编号给管理员检查后台执行情况。'}
        if approved['state']!='queued':return self.status(p.userid,address,approved,action.offset,action.limit,None)
        return {'type':'result','state':approved['state'],'send_batch_id':str(row['id']),
            'message':'本批授权已登记。后台逐封检查并发送，请用batch_status查询；不是已全部发送。'}
    def status(self,actor,address,row,offset,limit,context):
        records=self.sending.store.summaries(actor,address,[item['send_id'] for item in row['items']])
        public=[]
        for item,record in zip(row['items'][offset:offset+limit],records[offset:offset+limit]):
            payload=record['snapshot']['payload']
            public.append({'position':offset+len(public)+1,'draft_id':item['draft_id'],'to':payload['to'],
                'attachments':self.sending.pilot.attachment_summary(payload) if payload.get('attachments') else [],
                'subject':payload['subject'],'state':record['state'],'issues':item['issues']})
        result={'type':'result','send_batch_id':str(row['id']),'state':row['state'],'reason':row.get('reason',''),
            'counts':dict(Counter(record['state'] for record in records)),'total':len(records),'items':public,
            'next_offset':offset+len(public) if offset+len(public)<len(records) else None,
            'targets':[{'position':i+1,'to':record['snapshot']['payload']['to'],'subject':record['snapshot']['payload']['subject']} for i,record in enumerate(records)],
            'message':'审核前3封样稿及本批全部目标清单。仅发送这批冻结版本；质量不通过不能放行。SMTP接受不代表送达，原草稿保留。'}
        result['message']={'review':'请审核前3封样稿及本批全部目标；尚未发送。','blocked':'质量检查不通过，整批禁止放行；请修正或明确排除后重新预览。','queued':'本批已批准，等待后台执行。','running':'正在后台逐封检查与提交；未完成的邮件不能报告成功。','paused':'本批已暂停，请按原因和条目状态核对；不要重发结果不明的邮件。','completed':'本批全部邮件已获SMTP接受，不代表对方已收到。原草稿保留，勿重复发送。','cancelled':'后续发送已取消；SMTP已提交的邮件不能撤回。'}[row['state']]
        recipient_counts=Counter(record['snapshot']['payload']['to'].strip().casefold() for record in records)
        result['recipient_warnings']=[{'recipient':recipient,'count':count,'issue':'same_recipient_multiple_messages'} for recipient,count in recipient_counts.items() if count>1]
        result['quality_issues']=[{'position':i+1,'issues':item['issues']} for i,item in enumerate(row['items']) if item['issues']]
        if row['state']!='review' or offset:result.pop('targets',None)
        if row['state']=='review' and offset==0:
            result['samples']=[{'position':i+1,**{k:record['snapshot']['payload'][k] for k in ('to','subject','body')}} for i,record in enumerate(records[:3])]
            if context and context.get('actor')==actor:
                from app.mail.auto_save import issue_batch_review
                result['review_token']=issue_batch_review(context,str(row['id']),row['approval_hash'])
        return result
    def check_source(self,actor,address,row):
        if not row.get('source_batch_id'):return
        current={item['draft_id']:item for item in self.source_targets(actor,address,row['source_batch_id'])}
        for frozen in row['items']:
            actual=current.get(frozen['draft_id'])
            if not actual or any(actual.get(key)!=frozen.get(key) for key in ('source_id','source_version','source_action','expected_to')):
                raise ValueError('来源名单或草稿版本已变化')
    def run(self,actor,address,job):
        try:
            with self.store.lock(actor,address,job):
                row=self.store.get(actor,address,job)
                if row['state']!='queued':return
                self.store.state(actor,address,job,'running')
                stage='queue_start'
                try:
                    for index,item in enumerate(row['items']):
                        stage=f'item_{index+1}_approval_check'
                        fresh=self.store.get(actor,address,job)
                        expected=fingerprint({'policy':POLICY,'mailbox':address,'source':str(fresh.get('source_batch_id') or ''),'items':fresh['items']})
                        if expected!=fresh['approval_hash']:raise ValueError('批准范围指纹变化')
                        if fresh['state']=='cancelled':return
                        if os.getenv('UTIDE_MAIL_SEND_ENABLED')!='1' or fresh['policy_version']!=POLICY or not fresh.get('deadline') or fresh['deadline']<=datetime.now(timezone.utc):raise ValueError('执行授权过期或关闭')
                        stage=f'item_{index+1}_identity_check'
                        p,_=self.fresh(actor,address)
                        stage=f'item_{index+1}_source_check'
                        self.check_source(actor,address,fresh)
                        stage=f'item_{index+1}_draft_check'
                        record=self.sending.store.get(actor,address,item['send_id'])
                        if record['state']=='accepted':continue
                        if record['state']!='preview' or fingerprint(record['snapshot'])!=item['snapshot_hash'] or quality_issues(record['snapshot']['payload'],item.get('expected_to')):raise ValueError('内容或发送状态变化')
                        stage=f'item_{index+1}_draft_or_smtp'
                        result=self.sending.execute_prepared(p,address,record,fingerprint(['batch',job,fresh['grant_key'],item['send_id']]),batch_scope={'id':job,'approval_hash':fresh['approval_hash']})
                        if result['state']!='accepted':
                            stage=f'item_{index+1}_'+str(result['state'])
                            raise ValueError('提交失败或结果不明')
                        if index<len(row['items'])-1:self.sleep(max(1,min(60,int(os.getenv('UTIDE_MAIL_SEND_INTERVAL_SECONDS','2')))))
                    self.store.state(actor,address,job,'completed')
                except Exception:self.store.state(actor,address,job,'paused',stage)
        except Exception:
            # Never alter another active worker's state or repeat its SMTP operation.
            return

    def recover_queued(self):
        if os.getenv('UTIDE_MAIL_SEND_ENABLED')!='1':return
        for row in self.store.pending_approved(POLICY):
            self.executor.submit(self.run,row['actor_userid'],row['mailbox'],str(row['id']))
