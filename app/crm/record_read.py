"""Authorized bounded detail reads for the four CRM business objects."""
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from app.db import get_connection
from app.crm.record_update import FIELDS, TABLES

class RecordRead(BaseModel):
    model_config=ConfigDict(extra='forbid')
    kind:Literal['customer','contact','opportunity','activity']
    id:int=Field(ge=1)
    customer_id:int=Field(ge=1)

EXTRA={
    'customer':{'customer_code','db_customer_code','expected_purchase_qty_g','first_order_date','next_followup_date','notes'},
    'contact':{'contact_code','db_contact_code','notes'},
    'opportunity':{'db_opportunity_code','contact_id','expected_quantity_g','status'},
    'activity':{'db_activity_code','contact_id','opportunity_id','activity_type','channel','activity_date','raw_text','ai_summary','product_name','subject','customer_request','demand_quantity_g','demand_unit','target_unit_price','target_price_currency','is_quoted','quoted_unit_price','quote_currency','estimated_deal_amount','estimated_deal_currency','main_competitor','main_obstacle','next_action','next_followup_date','lost_reason','pause_reason','duration_minutes','is_effective','is_sample_sent','notes'},
}
COMMON={'id','customer_id','salesperson_userid','salesperson_name','created_at','updated_at','sync_status','last_synced_at'}


def read_record(principal, request, connect=get_connection):
    table='sales_activities' if request.kind=='activity' else TABLES[request.kind]
    with connect() as conn,conn.cursor() as cur:
        cur.execute('SET TRANSACTION READ ONLY')
        cur.execute('SELECT salesperson_userid FROM customers WHERE id=%s',(request.customer_id,))
        parent=cur.fetchone()
        if not parent:raise HTTPException(404,'未找到指定客户或无权读取')
        principal.require('crm','read',parent[0])
        cur.execute('SELECT row_to_json(t) FROM '+table+' t WHERE id=%s',(request.id,))
        found=cur.fetchone()
        if not found:raise HTTPException(404,'未找到指定记录或无权读取')
        row=found[0]
        if (row['id'] if request.kind=='customer' else row['customer_id'])!=request.customer_id:
            raise HTTPException(404,'未找到该客户下的指定记录')
        principal.require('crm','read',row.get('salesperson_userid'))
        allowed=COMMON|EXTRA[request.kind]|FIELDS.get(request.kind,set())
        result={key:value for key,value in row.items() if key in allowed}
        truncated=[]
        for key,value in result.items():
            if isinstance(value,str) and len(value)>6000:
                result[key]=value[:6000]
                truncated.append(key)
    return {'kind':request.kind,'record':result,'truncated_fields':truncated}
