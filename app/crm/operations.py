"""Thin independent-object coordinator over the existing CRM writers."""
from dataclasses import replace
from typing import Literal
import hashlib
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from psycopg.types.json import Jsonb
from app.access_control import load_principal, audit
from app.db import get_connection
from app.crm.models import CustomerInput, ContactInput, ActivityInput, OpportunityInput, ActorInput
from app.crm.customers import write_customer
from app.crm.contacts import write_contact
from app.crm.opportunities import write_opportunity
from app.crm.activities import write_activity

LOG = logging.getLogger(__name__)


class DuplicateCustomerError(ValueError):
    """A duplicate hint without revealing another salesperson's record."""


from app.crm.record_update import RecordUpdate, snapshot_record, apply_record
from app.crm.activity_update import ActivityUpdate, snapshot_update, apply_update


class IntakePayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    destination: Literal["customer", "lead", "candidate"] = "customer"
    owner_salesperson_id: str | None = Field(default=None,min_length=1,max_length=255)
    customer_id: int | None = Field(default=None,ge=1)
    activity_update: ActivityUpdate | None = None
    record_update: RecordUpdate | None = None
    identity_review_token: str | None = Field(default=None,min_length=4,max_length=200)
    identity_review_version: str | None = Field(default=None,pattern=r'^[0-9a-f]{64}$')
    customer: CustomerInput | None = None
    contact: ContactInput | None = None
    activity: ActivityInput | None = None
    opportunity: OpportunityInput | None = None

    @model_validator(mode='before')
    @classmethod
    def strict_fields(cls, value):
        if isinstance(value,dict):
            for key,model in [('customer',CustomerInput),('contact',ContactInput),('activity',ActivityInput),('opportunity',OpportunityInput)]:
                fields=value.get(key)
                if isinstance(fields,dict) and set(fields)-set(model.model_fields):
                    unknown=sorted(set(fields)-set(model.model_fields))
                    hint='；title 请改成 position' if key=='contact' and 'title' in unknown else ''
                    raise ValueError(f'{key} 不支持的业务字段：{", ".join(unknown)}；允许：{", ".join(model.model_fields)}{hint}')
        return value

    @model_validator(mode='after')
    def valid_operation(self):
        if self.record_update:
            if not self.customer_id or any((self.customer,self.contact,self.activity,self.opportunity,self.owner_salesperson_id,self.identity_review_token,self.activity_update)) or self.destination!='customer':
                raise ValueError('更新记录请只提交 customer_id 和 record_update')
            return self
        if self.activity_update:
            if not self.customer_id or any((self.customer,self.contact,self.activity,self.opportunity,self.owner_salesperson_id,self.identity_review_token)) or self.destination!='customer':
                raise ValueError('更新活动请只提交 customer_id 和 activity_update')
            return self
        if bool(self.identity_review_token)!=bool(self.identity_review_version):
            raise ValueError('主体核实凭据须附对应版本，请使用核实工具返回的完整资料重新预览')
        if self.identity_review_token and not self.customer:
            raise ValueError('主体核实凭据只能用于对应的新增客户预览')
        if bool(self.customer_id)==bool(self.customer):
            raise ValueError('请选择已有客户编号或新增客户资料，不能同时提供')
        if self.customer_id and self.owner_salesperson_id:
            if self.destination!='customer' or any((self.contact,self.activity,self.opportunity)):
                raise ValueError('客户改派请单独提交客户编号和新负责销售')
            return self
        if not any((self.customer,self.contact,self.activity,self.opportunity)):
            raise ValueError('没有需要录入的对象')
        if self.customer and not self.customer.customer_name.strip():
            raise ValueError('客户名称不能为空')
        if self.contact and not self.contact.contact_name.strip():
            raise ValueError('联系人名称不能为空')
        if self.activity and not self.activity.raw_text.strip():
            raise ValueError('活动原始资料不能为空')
        if self.opportunity and not self.opportunity.should_create_or_update:
            raise ValueError('商机录入需要明确should_create_or_update')
        if (self.destination!='customer' or self.owner_salesperson_id) and not self.customer:
            raise ValueError('请提供要新建的公司名称')
        if self.destination!='customer' and (self.activity or self.opportunity or self.identity_review_token):
            raise ValueError('线索和候选池录入仅支持公司及适用的联系人资料')
        if self.destination=='candidate' and (self.contact or self.owner_salesperson_id):
            raise ValueError('候选池仅保存公司资料，请移除联系人和负责人，或改选线索')
        if self.destination=='lead' and self.contact and not self.contact.email:
            raise ValueError('线索联系人缺少邮箱，请补充邮箱后重新预览')
        if self.destination != 'customer' and (self.customer and self.customer.notes or self.contact and self.contact.notes):
            raise ValueError('线索或候选池当前不支持备注保存；请保留原资料，移除本次备注后重新预览，或选择客户录入')
        if self.destination != 'customer' and self.customer and (self.customer.state or self.customer.city):
            raise ValueError('本次线索或候选池录入不支持独立省州、城市字段；请保留原资料，核对录入目标后重新预览')
        if self.destination != 'customer' and self.customer and (self.customer.expected_purchase_qty_g is not None or self.customer.purchase_frequency is not None):
            raise ValueError('本次线索或候选池录入不支持预计采购量、采购频率；请保留原资料，核对录入目标后重新预览')
        if self.destination != 'customer' and self.contact and any(getattr(self.contact,key) is not None for key in ('whatsapp','linkedin_url','preferred_contact_channel','status')):
            raise ValueError('本次线索录入不支持联系人社交渠道、首选渠道或状态；请保留原资料，核对录入目标后重新预览')
        return self


def authorize(p):
    if not p.salesperson_id:raise HTTPException(403,'缺少CRM销售映射')
    p.require('crm','write',p.salesperson_id)


def intake_review_state(payload,similar=None):
    if similar and similar.get('state')=='unavailable':return 'fixable'
    if similar and any(item.get('similarity_score',1) >= 0.50 for item in similar.get('items',())):
        return 'duplicate'
    return 'confirmable' if payload.customer and payload.contact is None and payload.destination!='candidate' else 'ok'


def snapshot(cur,p,payload,diagnostics=None):
    """Recheck related owner/state; hash stays private, never expose another owner's row."""
    authorize(p)
    if payload.destination=='lead':
        return 'independent-lead'
    if payload.record_update:
        return snapshot_record(cur,p,payload.customer_id,payload.record_update,diagnostics if diagnostics is not None else {})
    if payload.activity_update:
        return snapshot_update(cur,p,payload.customer_id,payload.activity_update,diagnostics if diagnostics is not None else {})
    if payload.customer_id:
        cur.execute('SELECT salesperson_userid,row_to_json(c) FROM customers c WHERE id=%s FOR UPDATE',(payload.customer_id,))
        row=cur.fetchone()
        if not row:raise HTTPException(404,'未找到客户')
        p.require('crm','write',row[0])
        if payload.owner_salesperson_id:
            if row[0]==payload.owner_salesperson_id:
                raise ValueError('客户已归该销售负责，无需改派')
            if diagnostics is not None:
                diagnostics['reassignment']={'customer_name':row[1]['customer_name'],
                    'previous_owner':row[1].get('salesperson_name') or row[0] or '未分配'}
        # Existing subordinate writers must not inherit broader rights through parent alone.
        for table,selected in (('contacts',payload.contact),('opportunities',payload.opportunity)):
            if selected is None:continue
            cur.execute('SELECT salesperson_userid,row_to_json(t) FROM '+table+' t WHERE customer_id=%s ORDER BY id FOR UPDATE',(payload.customer_id,))
            related=cur.fetchall()
            for item in related:p.require('crm','write',item[0])
            row=(row[0],[row[1],related])
        return hashlib.sha256(json.dumps(row,sort_keys=True,default=str).encode()).hexdigest()
    from app.leads.store import guard_customer_creation
    existing=guard_customer_creation(cur,p,payload.customer.customer_name,payload.contact.email if payload.contact else '',diagnostics=diagnostics)
    if existing is not None:raise DuplicateCustomerError('已有客户，请明确选择已有客户编号重新预览')
    return 'new-customer'


def assigned_owner(cur,p,payload):
    owner=payload.owner_salesperson_id
    if not owner:return p
    if (payload.customer_id or owner!=p.salesperson_id) and ('crm','admin') not in p.permissions:
        raise HTTPException(403,'只有CRM管理员可指定其他负责人')
    cur.execute('SELECT display_name FROM agent_users WHERE crm_salesperson_userid=%s AND is_active ORDER BY wecom_userid LIMIT 1',(owner,))
    row=cur.fetchone()
    if not row:raise ValueError('指定负责人缺少CRM销售映射，请核对销售编号')
    return replace(p,salesperson_id=owner,display_name=row[0] or owner)


def write_routed(cur,conn,p,payload,digest):
    if payload.record_update:return apply_record(cur,p,payload)
    if payload.activity_update:return apply_update(cur,p,payload)
    if payload.customer_id and payload.owner_salesperson_id:
        cur.execute('SELECT salesperson_userid FROM customers WHERE id=%s FOR UPDATE',(payload.customer_id,))
        previous=cur.fetchone()[0]
        cur.execute('''UPDATE customers SET salesperson_userid=%s,salesperson_name=%s,
            sync_status='pending',updated_at=NOW() WHERE id=%s RETURNING customer_code''',(p.salesperson_id,p.display_name,payload.customer_id))
        return {'customer':{'id':payload.customer_id,'created':False,'previous_owner':previous,
                            'owner_salesperson_id':p.salesperson_id,'owner_display_name':p.display_name,
                            'customer_code':cur.fetchone()[0]}}
    if payload.destination=='customer':return apply_objects(cur,p,payload)
    company=payload.customer
    if payload.destination=='candidate':
        cur.execute("""INSERT INTO customer_candidates(source,source_external_id,customer_name,country)
            VALUES('crm_intake',%s,%s,%s) RETURNING id""",(digest,company.customer_name,company.country_region))
        return {'candidate':{'id':cur.fetchone()[0],'created':True}}
    from psycopg.rows import dict_row
    from app.leads.store import name_key
    contact=payload.contact
    data=dict(company_name=company.customer_name,name_key=name_key(company.customer_name),website='',website_host='',
              source=company.source or 'CRM录入',email=(contact.email or '').strip().lower() if contact else '',
              contact_name=contact.contact_name if contact else '')
    cur.execute('''INSERT INTO leads(company_name,name_key,website,website_host,source,salesperson_userid,created_by)
        VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING id''',
        (data['company_name'],data['name_key'],'','',data['source'],p.salesperson_id,p.userid))
    lead_id=cur.fetchone()[0]
    if data['email']:
        cur.execute('INSERT INTO lead_contacts(lead_id,contact_name,email,source) VALUES(%s,%s,%s,%s)',
                    (lead_id,data['contact_name'],data['email'],data['source']))
    return {'lead':{'id':lead_id,'created':True}}


def apply_objects(cur,p,payload):
    authorize(p)
    data=SimpleNamespace(**payload.model_dump())
    for field in ('customer','contact','activity','opportunity'):setattr(data,field,getattr(payload,field))
    data.actor=ActorInput(wecom_userid=p.salesperson_id,display_name=p.display_name)
    result={}
    customer_id=payload.customer_id
    if payload.customer:
        customer_id,created=write_customer(cur,data,p)
        result['customer']=dict(id=customer_id,created=created)
    if customer_id:
        cur.execute('SELECT customer_code FROM customers WHERE id=%s',(customer_id,))
        row=cur.fetchone()
        if row and isinstance(row[0],str) and row[0].strip():
            result.setdefault('customer',dict(id=customer_id,created=False))['customer_code']=row[0]
    contact_id=None
    if payload.contact:
        contact_id,created=write_contact(cur,data,customer_id)
        result['contact']=dict(id=contact_id,created=created)
    opportunity_id=None
    if payload.opportunity:
        # Do not let legacy LIMIT 1 choose between multiple open opportunities.
        cur.execute("SELECT id FROM opportunities WHERE customer_id=%s AND LOWER(COALESCE(product_name,''))=LOWER(COALESCE(%s,'')) AND status='open' ORDER BY id FOR UPDATE",(customer_id,payload.opportunity.product_name))
        if len(cur.fetchall())>1:raise ValueError('存在多个候选商机，请先核对目标')
        opportunity_id,created=write_opportunity(cur,data,customer_id,contact_id)
        result['opportunity']=dict(id=opportunity_id,created=created)
    if payload.activity:
        data.activity.salesperson=p.display_name
        result['activity']=dict(id=write_activity(cur,data,customer_id,contact_id,opportunity_id),created=True)
    return result


def similar_customers(cur,name,excluded_customer_ids=(),excluded_lead_ids=()):
    """Read-only duplicate hint for a new customer; never blocks or fails the preview."""
    from psycopg.rows import dict_row
    try:
        # A savepoint keeps a failed lookup from poisoning the preview transaction.
        with cur.connection.transaction():
            from app.leads.store import fuzzy_candidates, name_key
            with cur.connection.cursor(row_factory=dict_row) as reader:
                options={'excluded_customer_ids':excluded_customer_ids} if excluded_customer_ids else {}
                if excluded_lead_ids:options['excluded_lead_ids']=excluded_lead_ids
                key=name_key(name)
                _private,public=fuzzy_candidates(reader,{'name_key':key},customer_only=True,**options)
                screening_hints=[]
    except Exception as error:
        LOG.warning('similar customer lookup unavailable: type=%s sqlstate=%s',type(error).__name__,getattr(error,'sqlstate',None))
        return dict(state='unavailable',items=[])
    items=list((public or {}).get('items') or [])
    return dict(state='ok',items=items[:5],screening_hints=screening_hints,truncated=bool(public.get('truncated')) or len(items)>5)


class IntakeService:
    def __init__(self,connect=get_connection,principal_loader=load_principal):
        self.connect=connect
        self.principal_loader=principal_loader

    def preview(self,p,payload):
        authorize(p)
        token='ci.'+secrets.token_urlsafe(32)
        with self.connect() as conn,conn.cursor() as cur:
            diagnostics={}
            owner=assigned_owner(cur,p,payload)
            version=snapshot(cur,p,payload,diagnostics=diagnostics)
            options=identity_exclusions(cur,p,payload,diagnostics=diagnostics)
            version=identity_snapshot(version,diagnostics)
            similar=similar_customers(cur,payload.customer.customer_name,**options) if payload.customer and payload.destination=='customer' else None
            sender=None
            if diagnostics.get('history_note') and payload.contact and payload.contact.email:
                cur.execute('''SELECT u.display_name,e.sent_at FROM customer_email_interactions e
                    JOIN agent_users u ON u.wecom_userid=e.actor_userid
                    JOIN user_resource_permissions r ON r.wecom_userid=e.actor_userid
                        AND lower(r.resource)='mail:' || lower(e.mailbox)
                    WHERE e.direction='outbound' AND lower(btrim(e.sender_email))=lower(e.mailbox)
                      AND e.sent_at IS NOT NULL AND e.customer_id IS NULL AND e.lead_id IS NULL
                      AND e.business_lead_id IS NULL
                      AND EXISTS(SELECT 1 FROM unnest(e.recipient_emails) a WHERE lower(btrim(a))=%s)
                    ORDER BY e.sent_at DESC,e.id DESC LIMIT 1''',(payload.contact.email.strip().lower(),))
                sender=cur.fetchone()
            cur.execute('INSERT INTO crm_operation_previews(token_hash,actor_userid,salesperson_userid,payload,snapshot_hash,expires_at) VALUES(%s,%s,%s,%s,%s,%s)',(hashlib.sha256(token.encode()).hexdigest(),p.userid,p.salesperson_id,Jsonb(payload.model_dump(mode='json')),version,datetime.now(timezone.utc)+timedelta(minutes=10)))
        preview=payload.model_dump(mode='json',exclude_none=True)
        if payload.customer:
            preview['destination_label']={'customer':'客户表','lead':'销售线索','candidate':'候选池'}[payload.destination]
            preview['destination_reason']={'customer':'按客户档案登记','lead':'按销售线索跟进','candidate':'暂存公司资料，待核实主体'}[payload.destination]
            if payload.destination!='candidate':preview['owner_display_name']=owner.display_name or owner.salesperson_id
        if diagnostics.get('reassignment'):
            preview.update(diagnostics['reassignment'],destination_label='客户改派',owner_display_name=owner.display_name)
        if (payload.customer and payload.destination!='candidate') or diagnostics.get('reassignment'):
            preview['resolved_owner_salesperson_id']=owner.salesperson_id
        if diagnostics.get('record_update'):preview['record_update_diff']=diagnostics['record_update']
        if diagnostics.get('activity_update'):preview['activity_update_diff']=diagnostics['activity_update']
        if diagnostics.get('history_note'):preview['history_note']=diagnostics['history_note']
        if sender and sender[0]:preview['history_note']+=' 最近已记录发信人：'+sender[0]+'（'+sender[1].date().isoformat()+'）。'
        if diagnostics.get('identity_notes'):preview['identity_review_notes']=diagnostics['identity_notes']
        if similar is not None:preview['similar_customers']=similar
        return dict(type='confirmation',confirmation_token=token,preview=preview,
                    review_state=intake_review_state(payload,similar),
                    message='请核对后确认；尚未写入业务表，确认后仅保存至PG，企微同步单独报告。')

    def confirm(self,p,token,request_id,include_company_only=False,*,batch_customer_ids=()):
        fresh=self.principal_loader(p.userid)
        if fresh.userid!=p.userid or not token.startswith('ci.'):raise HTTPException(403,'确认身份不匹配')
        authorize(fresh)
        digest=hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as conn,conn.cursor() as cur:
            cur.execute('SELECT salesperson_userid,payload,snapshot_hash,expires_at,result FROM crm_operation_previews WHERE token_hash=%s AND actor_userid=%s FOR UPDATE',(digest,fresh.userid))
            row=cur.fetchone()
            if not row:raise HTTPException(404,'未找到本人录入预览')
            if row[0]!=fresh.salesperson_id:raise HTTPException(403,'销售映射已变化')
            if row[4] is not None:return row[4]
            if row[3]<=datetime.now(timezone.utc):raise ValueError('预览过期，请重新核对')
            payload=IntakePayload.model_validate(row[1])
            if payload.customer and payload.contact is None and payload.destination!='candidate' and not include_company_only:
                raise ValueError('没有联系人，请明确选择只录公司后再执行')
            owner=assigned_owner(cur,fresh,payload)
            diagnostics={}
            options=identity_exclusions(cur,fresh,payload,batch_customer_ids,diagnostics)
            if identity_snapshot(snapshot(cur,fresh,payload),diagnostics)!=row[2]:raise ValueError('关联资料已变化，请重新预览')
            if payload.customer and payload.destination=='customer':
                state=intake_review_state(payload,similar_customers(cur,payload.customer.customer_name,**options))
                if state=='duplicate':raise ValueError('疑似重复客户，请查询公司名后选择已有客户编号；查不到请管理员核对')
                if state=='fixable':raise ValueError('查重服务暂不可用，请稍后重新预览；不是资料填写错误')
            result=dict(type='result',status='pg_saved',objects=write_routed(cur,conn,owner,payload,digest),sync_status='pending' if payload.destination=='customer' else 'not_configured',message='已保存至PG；尚未确认企微CRM同步成功。' if payload.destination=='customer' else '已保存至PG；该去向尚未配置企微同步。')
            cur.execute('UPDATE crm_operation_previews SET result=%s WHERE token_hash=%s',(Jsonb(result),digest))
            audit(fresh.userid,'crm','customer_reassign' if payload.customer_id and payload.owner_salesperson_id else 'independent_intake','success',request_id,conn)
            return result


def identity_snapshot(version,diagnostics):
    if not diagnostics.get('identity_scope'):return version
    return hashlib.sha256((version+'\n'+diagnostics['identity_scope']).encode()).hexdigest()


def identity_exclusions(cur,p,payload,batch_customer_ids=(),diagnostics=None):
    customers=list(batch_customer_ids);leads=[]
    if payload.identity_review_token:
        from app.crm.identity_review import reviewed_exclusions
        evidence=payload.model_dump(mode='json',exclude_none=True,exclude={'identity_review_token','identity_review_version','destination','owner_salesperson_id'})
        approved=reviewed_exclusions(cur,p,evidence,payload.identity_review_token,batch_customer_ids)
        if payload.identity_review_version!=approved['scope_hash']:
            raise ValueError('主体核实建议已变化，请重新查看并预览')
        customers.extend(approved['customer']);leads=approved['business_lead']
        if diagnostics is not None:diagnostics.update(identity_scope=approved['scope_hash'],identity_notes=approved['notes'])
    return {**({'excluded_customer_ids':customers} if customers else {}),
            **({'excluded_lead_ids':leads} if leads else {})}
