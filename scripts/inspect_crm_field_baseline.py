"""Read-only administrator inventory: schema, code hashes and configured mappings only."""
import hashlib
import importlib
import json
from pathlib import Path


TABLES=('customers','contacts','sales_activities','opportunities',
        'customer_email_interactions','mail_send_actions')
MODULES={'customers':('customers','CUSTOMER'), 'contacts':('contacts','CONTACT'),
         'sales_activities':('sales_activities','SALES_ACTIVITY'),
         'opportunities':('opportunities','OPPORTUNITY')}
FILES=('app/crm/models.py','app/crm/customers.py','app/crm/contacts.py',
       'app/crm/activities.py','app/crm/opportunities.py','app/crm/operations.py',
       'app/crm/record_update.py','app/crm/activity_update.py','app/sync_engine.py',
       'app/mail/sync.py','app/mail/crm_projection.py','app/mail/sending.py')


def main():
    from app.db import get_connection
    with get_connection() as conn:
        conn.execute('SET TRANSACTION READ ONLY')
        conn.execute("SET LOCAL statement_timeout='10s'")
        database=conn.execute('SELECT current_database()').fetchone()[0]
        if database!='utide_test':raise ValueError('Expected test database')
        rows=conn.execute('''SELECT table_name,column_name,data_type,is_nullable,
            character_maximum_length,numeric_precision,numeric_scale
            FROM information_schema.columns
            WHERE table_schema='public' AND table_name=ANY(%s)
            ORDER BY table_name,ordinal_position''',(list(TABLES),)).fetchall()
    result={'database':database,'read_only':True,'business_data_read':False,
            'tables':{table:[] for table in TABLES},'mappings':{},'source_hashes':{}}
    keys=('name','type','nullable','max_length','precision','scale')
    for table,*values in rows:result['tables'][table].append(dict(zip(keys,values)))
    for table,(module,prefix) in MODULES.items():
        mapping=importlib.import_module('app.mappings.'+module)
        fields=getattr(mapping,prefix+'_FIELD_MAP')
        types=getattr(mapping,prefix+'_FIELD_TYPES')
        result['mappings'][table]={name:{'configured':bool(identifier),'type':types.get(name)}
                                    for name,identifier in fields.items()}
    root=Path('/app')
    for name in FILES:
        p=root/name
        result['source_hashes'][name]=hashlib.sha256(p.read_bytes().replace(b'\r\r\n',b'\n').replace(b'\r\n',b'\n')).hexdigest() if p.is_file() else None
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    try:main()
    except Exception as error:
        print(json.dumps({'read_only':True,'error_type':type(error).__name__,
                          'message':'核对未完成；未修改配置或业务数据。'},ensure_ascii=False))
        raise SystemExit(1)
