"""Explicit version-bound MOVE to Trash. Historical and send ledgers are retained."""
from contextlib import contextmanager
from datetime import datetime,timezone
from email import policy
from email.parser import BytesParser
import hashlib,json,os,re,time,uuid
from pathlib import Path
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field
from app.db import get_connection
from app.document_files import save as save_json,ROOT as FILE_ROOT
from app.mail.pilot import PilotService,exact_draft_candidates,quote_folder
from app.mail.draft_recovery import uidvalidity

def fingerprint(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()

class CleanupAction(BaseModel):
    model_config=ConfigDict(extra='forbid')
    action:Literal['list','preview','confirm','status','expire_pending']
    draft_ids:list[uuid.UUID]=Field(default_factory=list,max_length=20)
    job_id:uuid.UUID|None=None
    q:str=Field(default='',max_length=200)
    limit:int=Field(default=10,ge=1,le=20)

class CleanupRepository:
    def list(self,actor,address,q,limit):
        with get_connection() as conn:
            rows=conn.execute("SELECT id,payload->>'subject',created_at FROM mail_pilot_actions WHERE actor_userid=%s AND mailbox=%s AND state='draft_created' AND payload->>'subject' ILIKE %s ORDER BY created_at DESC LIMIT %s",(actor,address,'%'+q+'%',limit)).fetchall()
        return [{'draft_id':str(r[0]),'subject':r[1],'created_at':r[2].isoformat()} for r in rows]
    def expire(self,actor,address):
        with get_connection() as conn:
            rows=conn.execute("UPDATE mail_pilot_actions SET state='cancelled',result='expired_pending',updated_at=NOW() WHERE actor_userid=%s AND mailbox=%s AND state='pending' AND expires_at<=NOW() RETURNING id",(actor,address)).fetchall()
        return len(rows)
    @contextmanager
    def guard(self,actor,address,draft):
        # Same lock namespace as SMTP claim: MOVE and send cannot claim together.
        with get_connection() as conn:
            key=f'mail-send:{actor}:{address}:{draft}'
            conn.execute('SELECT pg_advisory_lock(hashtextextended(%s,0))',(key,));conn.commit()
            try:
                row=conn.execute("SELECT 1 FROM mail_send_actions WHERE actor_userid=%s AND mailbox=%s AND draft_id=%s AND state IN ('sending','outcome_unknown') LIMIT 1",(actor,address,draft)).fetchone()
                if row:raise ValueError('发送正在执行或结果不明，不能清理')
                yield
            finally:conn.execute('SELECT pg_advisory_unlock(hashtextextended(%s,0))',(key,))
    def observe(self,actor,address,draft,state,folder):
        with get_connection() as conn:
            row=conn.execute('SELECT result FROM mail_pilot_actions WHERE id=%s AND actor_userid=%s AND mailbox=%s FOR UPDATE',(draft,actor,address)).fetchone()
            if not row:raise ValueError('草稿归属已变化')
            try:data=json.loads(row[0] or '{}')
            except (ValueError,TypeError):data={'historical_receipt':row[0]}
            if not isinstance(data,dict):raise ValueError('原收据结构未知')
            data.update(mailbox_state=state,observed_folder=folder,checked_at=datetime.now(timezone.utc).isoformat())
            conn.execute('UPDATE mail_pilot_actions SET result=%s,updated_at=NOW() WHERE id=%s AND actor_userid=%s AND mailbox=%s',
                (json.dumps(data,ensure_ascii=False),draft,actor,address))

class CleanupService:
    def __init__(self,root=None,pilot=None,repository=None):
        self.root=Path(root) if root is not None else FILE_ROOT/'mail_operations'
        self.pilot=pilot or PilotService();self.repo=repository or CleanupRepository()
    def path(self,actor,identifier):
        p=self.root/hashlib.sha256(actor.encode()).hexdigest()[:32]/(str(uuid.UUID(str(identifier)))+'.json')
        if p.is_symlink() or not p.resolve().is_relative_to(self.root.resolve()):raise ValueError('Unsafe cleanup path')
        return p
    def current(self,p,address,identifier):
        row=self.pilot.store.draft(p,address,str(identifier))
        if row['state']!='draft_created':raise ValueError('仅可清理已创建、可核对的本人草稿')
        box=None
        try:
            box,folder=self.pilot.connector(p.userid)
            if box.select(quote_folder(folder),readonly=True)[0]!='OK':raise ValueError('草稿箱不可读')
            validity=uidvalidity(box);uid,raw=exact_draft_candidates(box,row)
            message=BytesParser(policy=policy.default).parsebytes(raw)
            return {'draft_id':str(identifier),'uid':uid.decode(),'uidvalidity':validity,
                'raw_hash':hashlib.sha256(raw.replace(b'\r\n',b'\n')).hexdigest(),
                'subject':str(message.get('Subject','')),'to':str(message.get('To','')),'date':str(message.get('Date','')),'folder':folder}
        finally:
            if box:
                try:box.logout()
                except Exception:pass
    def handle(self,principal,request,grant=None,context=None):
        data=CleanupAction.model_validate(request);p=self.pilot.principal_loader(principal.userid)
        if not p or p.userid!=principal.userid:raise HTTPException(403,'身份已变化')
        address=self.pilot.authorize(p,'write')
        if data.action=='expire_pending':
            return {'type':'result','state':'expired_pending_cancelled','count':self.repo.expire(p.userid,address),
                'message':'仅取消过期待确认记录，历史保留；未删除或移动邮箱邮件。'}
        if data.action=='list':
            rows=self.repo.list(p.userid,address,data.q,data.limit);items=[]
            for row in rows:
                try:live=self.current(p,address,row['draft_id']);items.append({**row,'to':live['to'],'mailbox_state':'present'})
                except Exception:items.append({**row,'mailbox_state':'unverified'})
            return {'type':'result','state':'cleanup_candidates','items':items,'message':'仅列本人系统生成草稿；unverified不能当作仍存在。未移动。'}
        if data.action=='preview':
            if not data.draft_ids or len(set(data.draft_ids))!=len(data.draft_ids):raise ValueError('请选择不重复的本人草稿')
            items=[self.current(p,address,value) for value in data.draft_ids]
            job={'id':str(uuid.uuid4()),'actor':p.userid,'mailbox':address,'state':'preview','items':items,
                'version_hash':fingerprint(items),'expires_at':time.time()+600,'results':[]}
            path=self.path(p.userid,job['id']);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700);save_json(path,job)
            return self.report(job,context)
        if not data.job_id or data.draft_ids:raise ValueError('请指定清理任务')
        path=self.path(p.userid,data.job_id)
        if not path.is_file():raise HTTPException(404,'未找到本人的清理任务')
        job=json.loads(path.read_text())
        if job['actor']!=p.userid or job['mailbox']!=address:raise HTTPException(403,'清理任务归属变化')
        if data.action=='status':return self.report(job)
        scope={'job_id':job['id'],'version_hash':job['version_hash']}
        if not grant or grant.get('intent')!='cleanup' or grant.get('actor')!=p.userid or grant.get('scope')!=scope:raise HTTPException(403,'请本人确认这批草稿移入垃圾箱')
        lock=path.with_suffix('.lock')
        try:fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        except FileExistsError:return {'type':'result','state':'executing','message':'清理执行中或曾中断；请查结果，不重复移动。'}
        os.close(fd)
        try:
            job=json.loads(path.read_text())
            if job['state']!='preview':return self.report(job)
            if job['expires_at']<=time.time():raise ValueError('清理预览已过期')
            job['state']='executing';save_json(path,job)
            for item in job['items']:
                box=None;attempted=False
                try:
                    fresh=self.pilot.principal_loader(p.userid)
                    if not fresh or fresh.userid!=p.userid or self.pilot.authorize(fresh,'write')!=address:raise ValueError('邮箱权限已变化')
                    with self.repo.guard(p.userid,address,item['draft_id']):
                        current=self.current(fresh,address,item['draft_id'])
                        if current!=item:raise ValueError('草稿版本变化；未移动')
                        box,folder=self.pilot.connector(p.userid)
                        if b'MOVE' not in {c.upper() if isinstance(c,bytes) else c.upper().encode() for c in box.capabilities}:raise ValueError('服务器不支持安全MOVE；请手工移入垃圾箱')
                        status,folders=box.list();trash=[]
                        for line in folders or []:
                            if isinstance(line,bytes) and b'\\trash' in line.lower().split(b')',1)[0]:
                                match=re.search(rb'(?:"([^"]+)"|([^ ]+))$',line)
                                if match:trash.append((match[1] or match[2]).decode('ascii'))
                        if status!='OK' or len(trash)!=1 or trash[0]==folder:raise ValueError('无法唯一确认垃圾箱')
                        if box.select(quote_folder(folder),readonly=False)[0]!='OK' or uidvalidity(box)!=item['uidvalidity']:raise ValueError('草稿箱版本变化')
                        # Re-read on the exact connection used for MOVE.
                        old=self.pilot.store.draft(fresh,address,item['draft_id']);uid,raw=exact_draft_candidates(box,old)
                        if uid.decode()!=item['uid'] or hashlib.sha256(raw.replace(b'\r\n',b'\n')).hexdigest()!=item['raw_hash']:raise ValueError('草稿已变化')
                        self.repo.observe(p.userid,address,item['draft_id'],'cleanup_in_progress',folder)
                        attempted=True
                        status,_=box.uid('MOVE',uid,quote_folder(trash[0]))
                        if status!='OK':raise RuntimeError('MOVE未明确成功')
                        self.repo.observe(p.userid,address,item['draft_id'],'in_trash',trash[0])
                        job['results'].append({'draft_id':item['draft_id'],'state':'moved_to_trash'})
                except Exception:
                    job['state']='outcome_unknown' if attempted else 'stopped'
                    job['results'].append({'draft_id':item['draft_id'],'state':job['state']})
                    save_json(path,job);return self.report(job)
                finally:
                    if box:
                        try:box.logout()
                        except Exception:pass
                save_json(path,job)
            job['state']='completed';save_json(path,job);return self.report(job)
        finally:lock.unlink(missing_ok=True)
    def report(self,job,context=None):
        result={'type':'result','state':job['state'],'job_id':job['id'],'count':len(job['items']),
            'items':[{k:item[k] for k in ('draft_id','subject','to','date')} for item in job['items']],
            'results':job['results'],'scope':{'job_id':job['id'],'version_hash':job['version_hash']},
            'message':'仅在本人明确确认后移到垃圾箱，不永久删除；历史及发送记录保留。执行中/结果不明不重复移动。'}
        if context and context.get('actor')==job['actor'] and job['state']=='preview':
            from app.mail.auto_save import issue_operation_review
            result['review_token']=issue_operation_review(context,'cleanup_review',result['scope'])
        return result
