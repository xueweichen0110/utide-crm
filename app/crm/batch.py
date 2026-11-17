"""Bounded CRM batches reuse per-item persistent confirmation and idempotence."""
import uuid
import hashlib
import json
from pydantic import BaseModel,ConfigDict,Field
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.db import get_connection
from app.crm.operations import IntakePayload,IntakeService,authorize,intake_review_state,DuplicateCustomerError

def immutable_scope(items):
    selected=[[item['row'],item['preview'],item['token']] for item in items]
    for index,item in enumerate(items):
        if 'review_state' in item:selected[index].append(item['review_state'])
        if 'request_hash' in item:selected[index].append(item['request_hash'])
    return hashlib.sha256(json.dumps(selected,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def validate_scope(row):
    if not row.get('scope_hash') or row['scope_hash']!=immutable_scope(row['items']):
        raise ValueError('批次预览内容已变化，请重新核对')


class BatchPreview(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request_key:uuid.UUID
    items:list[dict]=Field(min_length=1,max_length=50)

class BatchAction(BaseModel):
    model_config=ConfigDict(extra='forbid')
    action:str
    batch_id:uuid.UUID
    scope_hash:str | None = Field(default=None,pattern=r"^[0-9a-f]{64}$")
    include_company_only:bool = False
    selected_rows:list[int] | None = Field(default=None,min_length=1,max_length=50)

class BatchStore:
    def replay(self,p,batch_id,request_hash):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT items,salesperson_userid FROM crm_intake_batches WHERE id=%s AND actor_userid=%s',(batch_id,p.userid))
            row=cur.fetchone()
            if row is None:return False
            if row['salesperson_userid']!=p.salesperson_id:raise HTTPException(403,'销售映射已变化')
            if not row['items'] or any(item.get('request_hash')!=request_hash for item in row['items']):
                raise ValueError('请求编号对应的资料不同或属于旧预览，请查看原批次后重新预览')
            return True

    def load(self,p,batch_id):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM crm_intake_batches WHERE id=%s AND actor_userid=%s',(batch_id,p.userid))
            row=cur.fetchone()
            if not row:raise HTTPException(404,'未找到本人CRM批次')
            if row['salesperson_userid']!=p.salesperson_id:raise HTTPException(403,'销售映射已变化，请重新审核')
            validate_scope(row)
            return dict(row)

    def create(self,p,batch_id,items):
        with get_connection() as conn,conn.cursor() as cur:
            cur.execute('INSERT INTO crm_intake_batches(id,actor_userid,salesperson_userid,items,scope_hash,state) VALUES(%s,%s,%s,%s,%s,\'review\') ON CONFLICT(id) DO NOTHING RETURNING id',(batch_id,p.userid,p.salesperson_id,Jsonb(items),immutable_scope(items)))
            if not cur.fetchone():raise HTTPException(409,'请求编号已使用，请查看原批次，不重复创建')

    def state(self,p,batch_id,state):
        with get_connection() as conn,conn.cursor() as cur:
            cur.execute("UPDATE crm_intake_batches SET state=%s WHERE id=%s AND actor_userid=%s AND salesperson_userid=%s AND state<>'cancelled'",(state,batch_id,p.userid,p.salesperson_id))

    def result(self,p,batch_id,index,result):
        with get_connection() as conn,conn.cursor() as cur:
            cur.execute('UPDATE crm_intake_batches SET items=jsonb_set(items,%s,%s) WHERE id=%s AND actor_userid=%s AND salesperson_userid=%s',([str(index),'result'],Jsonb(result),batch_id,p.userid,p.salesperson_id))

    def approve(self,p,batch_id,scope_hash,include_company_only,selected_rows=None):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM crm_intake_batches WHERE id=%s AND actor_userid=%s FOR UPDATE',(batch_id,p.userid))
            row=cur.fetchone()
            if not row or row['salesperson_userid']!=p.salesperson_id:raise HTTPException(403,'批次归属变化')
            validate_scope(row)
            if row['state']=='cancelled':raise ValueError('批次已取消')
            if scope_hash and row['scope_hash']!=scope_hash:raise ValueError('确认范围变化')
            if selected_rows is not None:
                selected=set(selected_rows)
                available={item['row'] for item in row['items']}
                if len(selected)!=len(selected_rows) or not selected<=available:
                    raise ValueError('所选行不属于当前预览或存在重复行号')
                if any(item.get('approved',row['state']=='approved' and 'review_state' not in item) and item.get('result') is None and item['row'] not in selected for item in row['items']):
                    raise ValueError('原批次仍有其他已批准行待处理，请先核对批次状态')
            for item in row['items']:
                if selected_rows is not None and item['row'] not in selected:
                    if item.get('result') is None:item['approved']=False
                    continue
                state=item.get('review_state','ok' if item['token'] else 'fixable')
                item['approved']=bool(item.get('approved')) or state=='ok' or (include_company_only and state=='confirmable')
            cur.execute("UPDATE crm_intake_batches SET state='approved',items=%s WHERE id=%s",(Jsonb(row['items']),batch_id))

    def run_item(self,p,batch_id,index,execute,expected_scope_hash=None):
        # Cancellation's UPDATE takes this same row lock, so it cannot return
        # before an already-running item finishes. No later item starts after it.
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM crm_intake_batches WHERE id=%s AND actor_userid=%s FOR UPDATE',(batch_id,p.userid))
            row=cur.fetchone()
            if not row or row['salesperson_userid']!=p.salesperson_id:raise HTTPException(403,'批次归属变化')
            validate_scope(row)
            if expected_scope_hash and row['scope_hash']!=expected_scope_hash:raise ValueError('确认范围变化')
            if row['state']!='approved':return False
            item=row['items'][index]
            if item['result'] is not None:return False
            if item.get('review_state') in ('fixable','duplicate'):return False
            if 'review_state' in item and not item.get('approved'):return False
            try:result=execute(item['token'])
            except (ValueError,HTTPException) as error:
                from app.crm.errors import intake_error_message,intake_error_code
                result=dict(status='needs_review',reason_code=intake_error_code(error),message=intake_error_message(error)+'；本次确认未完成，请先核对原操作结果')
            cur.execute('UPDATE crm_intake_batches SET items=jsonb_set(items,%s,%s) WHERE id=%s',([str(index),'result'],Jsonb(result),batch_id))
            return True

class BatchService:
    def __init__(self,store=None,intake=None):
        self.store=store or BatchStore()
        self.intake=intake or IntakeService()

    def preview(self,p,data):
        authorize(p)
        request_hash=hashlib.sha256(json.dumps(data.items,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        replay=getattr(self.store,'replay',None)
        if replay and replay(p,str(data.request_key),request_hash) is True:return self.status(p,str(data.request_key))
        items=[]
        for index,raw in enumerate(data.items):
            payload=None
            try:
                payload=IntakePayload.model_validate(raw)
                preview=self.intake.preview(p,payload)
                state=preview.get('review_state') or intake_review_state(payload,preview['preview'].get('similar_customers'))
                blocked=state in ('fixable','duplicate')
                message='名称疑似重复，本行未录入。请按候选公司名查询，或使用主体核实判断是否同一家；查不到请管理员核对。' if state=='duplicate' else '暂时无法完成重复检查，本行未录入；请稍后重试，持续失败请联系管理员；无需修改客户资料'
                items.append(dict(row=index+1,preview=preview['preview'],review_state=state,approved=False,
                                  token=None if blocked else preview['confirmation_token'],
                                  result=dict(status='needs_review',message=message) if blocked else None))
            except (ValueError,HTTPException) as error:
                if payload is not None:
                    display=payload.model_dump(mode='json',exclude_none=True)
                elif isinstance(raw.get('customer'),dict):
                    display={'customer':{'customer_name':str(raw['customer'].get('customer_name',''))[:255]}}
                else:
                    display={}
                from app.crm.errors import intake_error_message,intake_error_code
                reason=intake_error_message(error)
                items.append(dict(row=index+1,preview=display,review_state='duplicate' if isinstance(error,DuplicateCustomerError) else 'fixable',token=None,
                                  result=dict(status='needs_review',reason_code=intake_error_code(error),message=f'第 {index+1} 行：{reason}；未写入')))
        for item in items:item['request_hash']=request_hash
        self.store.create(p,str(data.request_key),items)
        return self.status(p,str(data.request_key))

    def status(self,p,batch_id):
        authorize(p)
        row=self.store.load(p,batch_id)
        return dict(batch_id=str(batch_id),state=row['state'],scope_hash=row.get('scope_hash') or immutable_scope(row['items']),items=[{k:v for k,v in item.items() if k not in ('token','request_hash')} for item in row['items']],
                    has_more=any(item['result'] is None and (row['state']=='review' or item.get('approved','review_state' not in item)) for item in row['items']),message='确认录入仅写可直接录入行；没有联系人的也录包含已展示的无联系人行。异常与疑似重复不写入。每次最多10行，resume仅续办已批准范围。')

    def handle(self,p,action,batch_id,request_id,expected_scope_hash=None,include_company_only=False,selected_rows=None):
        authorize(p)
        if selected_rows is not None and (action!='confirm' or not expected_scope_hash):
            raise ValueError('仅可在确认原预览时选择行')
        row=self.store.load(p,batch_id)
        if action=='status':return self.status(p,batch_id)
        if action=='cancel':
            self.store.state(p,batch_id,'cancelled')
            return self.status(p,batch_id)
        if action not in ('confirm','resume'):raise ValueError('未知CRM批次动作')
        if row['state']=='cancelled':raise ValueError('批次已取消，不会重新启动')
        if expected_scope_hash and row.get('scope_hash')!=expected_scope_hash:raise ValueError('确认范围变化，请重新预览')
        if action=='confirm':
            if selected_rows is None:
                self.store.approve(p,batch_id,expected_scope_hash,include_company_only)
            else:
                self.store.approve(p,batch_id,expected_scope_hash,include_company_only,selected_rows)
            row=self.store.load(p,batch_id)
        elif row['state']!='approved':raise ValueError('必须先确认批次')
        processed=0
        for index,item in enumerate(row['items']):
            if item['result'] is not None:continue
            if item.get('review_state') in ('fixable','duplicate'):continue
            if 'review_state' in item and not item.get('approved'):continue
            try:
                def execute(token):
                    # Read durable results of this actor's validated batch, never model IDs.
                    siblings=self.store.load(p,batch_id)['items']
                    ids=[]
                    for sibling in siblings:
                        saved=sibling.get('result') or {}
                        customer=(saved.get('objects') or {}).get('customer') or {}
                        if saved.get('status')=='pg_saved' and customer.get('created') is True:
                            ids.append(customer['id'])
                    options={'batch_customer_ids':ids} if ids else {}
                    if item.get('review_state')=='confirmable':
                        return self.intake.confirm(p,token,request_id,include_company_only=True,**options)
                    return self.intake.confirm(p,token,request_id,**options)
                completed=self.store.run_item(p,batch_id,index,execute,expected_scope_hash=expected_scope_hash)
            except Exception:
                # Keep the original item pending on an unknown outcome. Its own
                # confirmation result is durable, so resume never blindly replays.
                break
            if completed:processed+=1
            if processed>=10:break
        return self.status(p,batch_id)
