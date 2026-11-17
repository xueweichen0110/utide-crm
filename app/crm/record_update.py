"""Whitelisted in-place CRM updates using the existing intake confirmation token."""
import hashlib
import json
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,model_validator
from fastapi import HTTPException

FIELDS={
 'customer':{'customer_name','customer_type','country_region','source','status','state','city','customer_rating','purchase_frequency'},
 'contact':{'contact_name','position','department','email','phone','whatsapp','linkedin_url','preferred_contact_channel','status'},
 'opportunity':{'product_name','stage','purchase_frequency','decision_maker','customer_need','core_concern','next_action','expected_close_cycle','customer_supply_chain_role','purchase_source','purchase_specifications','unit','core_quality_kpi'},
}
NUMERIC_FIELDS={
 'customer':{'expected_purchase_qty_g':(14,3)},
 'contact':{},
 'opportunity':{'expected_quantity_g':(14,3)},
}
DATE_FIELDS={'customer':{'first_order_date','next_followup_date'},'contact':set(),'opportunity':set()}
for kind in FIELDS:
 FIELDS[kind].update(NUMERIC_FIELDS[kind])
 FIELDS[kind].update(DATE_FIELDS[kind])
TABLES={'customer':'customers','contact':'contacts','opportunity':'opportunities'}

class RecordUpdate(BaseModel):
 model_config=ConfigDict(extra='forbid')
 kind:Literal['customer','contact','opportunity']
 id:int=Field(ge=1)
 fields:dict[str,str|int|float|bool|None]=Field(default_factory=dict)
 append_notes:str|None=None
 @model_validator(mode='after')
 def valid(self):
  if set(self.fields)-FIELDS[self.kind]:raise ValueError('包含不支持更新的字段')
  # Null means omitted, preserving the stored value. Explicit clearing is not supported.
  self.fields={key:value for key,value in self.fields.items() if value is not None}
  for key,value in self.fields.items():
   if key in NUMERIC_FIELDS[self.kind]:
    if isinstance(value,bool):raise ValueError('数量必须是数字')
    try:number=Decimal(str(value))
    except InvalidOperation:raise ValueError('数量格式不正确')
    precision,scale=NUMERIC_FIELDS[self.kind][key]
    if not number.is_finite() or number<0 or number>=Decimal(10)**(precision-scale) or number.as_tuple().exponent < -scale:
     raise ValueError('数量超出支持范围或小数位数')
    self.fields[key]=str(number)
   elif key in DATE_FIELDS[self.kind]:
    if not isinstance(value,str):raise ValueError('日期请使用 YYYY-MM-DD')
    try:parsed=date.fromisoformat(value)
    except ValueError:raise ValueError('日期请使用 YYYY-MM-DD')
    if parsed.isoformat()!=value:raise ValueError('日期请使用 YYYY-MM-DD')
   elif not isinstance(value,str) or not value.strip():
    raise ValueError('文本字段不能为空；空白请省略')
  if self.kind=='opportunity' and self.append_notes:raise ValueError('商机表没有备注字段')
  if not self.fields and not (self.append_notes or '').strip():raise ValueError('请提供更新内容')
  return self

def inspect_record(cur,p,customer_id,update):
 table=TABLES[update.kind]
 # Lock parent before child consistently across all generic operations.
 cur.execute('SELECT salesperson_userid FROM customers WHERE id=%s FOR UPDATE',(customer_id,))
 parent=cur.fetchone()
 if not parent:raise HTTPException(404,'未找到客户')
 p.require('crm','write',parent[0])
 cur.execute('SELECT row_to_json(t) FROM '+table+' t WHERE id=%s FOR UPDATE',(update.id,))
 found=cur.fetchone()
 if not found:raise HTTPException(404,'未找到要更新的记录')
 row=found[0]
 if (row['id'] if update.kind=='customer' else row['customer_id'])!=customer_id:
  raise ValueError('记录不属于指定客户')
 p.require('crm','write',row.get('salesperson_userid'))
 return row

def snapshot_record(cur,p,customer_id,update,diagnostics):
 row=inspect_record(cur,p,customer_id,update)
 after=dict(update.fields)
 if update.kind=='customer' and 'customer_name' in after:
  cur.execute('SELECT id FROM customers WHERE lower(btrim(customer_name))=lower(btrim(%s)) AND id<>%s LIMIT 1',(after['customer_name'],update.id))
  if cur.fetchone():raise ValueError('修改后的公司名称已存在，请先核实主体')
 if update.kind=='contact' and after.get('email'):
  cur.execute('SELECT id FROM contacts WHERE customer_id=%s AND lower(btrim(email))=lower(btrim(%s)) AND id<>%s LIMIT 1',(customer_id,after['email'],update.id))
  if cur.fetchone():raise ValueError('该客户下已有相同邮箱联系人，请核对记录')

 if update.append_notes and update.kind!='opportunity':
  notes=row.get('notes') or ''
  addition=update.append_notes.strip()
  if addition not in notes:notes=notes.rstrip()+('\n' if notes.strip() else '')+addition
  after['notes']=notes
 diagnostics['record_update']=dict(kind=update.kind,id=update.id,before={k:row.get(k) for k in after},after=after)
 return hashlib.sha256(json.dumps(row,sort_keys=True,default=str).encode()).hexdigest()

def apply_record(cur,p,payload):
 diagnostics={}
 snapshot_record(cur,p,payload.customer_id,payload.record_update,diagnostics)
 update=payload.record_update
 after=diagnostics['record_update']['after']
 assignments=','.join(key+'=%s' for key in after)
 cur.execute('UPDATE '+TABLES[update.kind]+' SET '+assignments+",updated_at=NOW(),sync_status='pending' WHERE id=%s",(*after.values(),update.id))
 return {update.kind:{'id':update.id,'created':False}}
