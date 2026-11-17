"""Offline field coverage inventory; never connects to PG or WeCom."""
import ast
import inspect
from pathlib import Path
import re
from app.crm.models import CustomerInput,ContactInput,ActivityInput,OpportunityInput
from app.crm.record_update import FIELDS
from app.mappings.customers import CUSTOMER_FIELD_MAP
from app.mappings.contacts import CONTACT_FIELD_MAP
from app.mappings.sales_activities import SALES_ACTIVITY_FIELD_MAP
from app.mappings.opportunities import OPPORTUNITY_FIELD_MAP


def main():
    from app.crm.customers import write_customer
    from app.crm.contacts import write_contact
    from app.crm.activities import write_activity
    from app.crm.opportunities import write_opportunity
    rows=['# CRM字段静态覆盖盘点（2026-11-14）','',
          '仅反映本地代码，不代表服务器表结构或智能表格验收。关联派生字段、系统字段不要求开放录入。更新白名单列只统计record_update.fields；备注走append_notes，活动更新走activity_update，不能因该列为否认定不支持更新。', '',
          '| 对象 | 字段 | 新建接收 | INSERT列 | 更新白名单 | 同步映射 |',
          '| --- | --- | --- | --- | --- | --- |']
    for kind,model,writer,mapping in [('customer',CustomerInput,write_customer,CUSTOMER_FIELD_MAP),
            ('contact',ContactInput,write_contact,CONTACT_FIELD_MAP),
            ('activity',ActivityInput,write_activity,SALES_ACTIVITY_FIELD_MAP),
            ('opportunity',OpportunityInput,write_opportunity,OPPORTUNITY_FIELD_MAP)]:
        source=inspect.getsource(writer)
        sql='\n'.join(n.value for n in ast.walk(ast.parse(source)) if isinstance(n,ast.Constant) and isinstance(n.value,str))
        inserts=set()
        for match in re.finditer(r'INSERT\s+INTO\s+\w+\s*\((.*?)\)\s*VALUES',sql,re.S|re.I):
            inserts.update(column.strip() for column in match.group(1).split(','))
        for field in sorted(set(model.model_fields)|set(mapping)|FIELDS.get(kind,set())):
            values=[field in model.model_fields,field in inserts,field in FIELDS.get(kind,set()),bool(mapping.get(field))]
            rows.append('| '+kind+' | '+field+' | '+' | '.join('是' if v else '否' for v in values)+' |')
    target=Path(__file__).resolve().parents[1]/'docs/crm-field-coverage-20261114.md'
    target.write_text('\n'.join(rows)+'\n',encoding='utf-8')
    print(target)


if __name__=='__main__':main()
