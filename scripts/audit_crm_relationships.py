"""Read-only PG relationship audit. Run inside the matching API container."""
import argparse,json,uuid
from app.db import get_connection
from psycopg.rows import dict_row

CHECKS={
 'contact_missing_customer':"SELECT t.id,t.customer_id FROM contacts t LEFT JOIN customers c ON c.id=t.customer_id WHERE c.id IS NULL",
 'opportunity_missing_customer':"SELECT t.id,t.customer_id FROM opportunities t LEFT JOIN customers c ON c.id=t.customer_id WHERE c.id IS NULL",
 'opportunity_contact_wrong_customer':"SELECT t.id,t.customer_id,t.contact_id,c.customer_id AS contact_customer_id FROM opportunities t LEFT JOIN contacts c ON c.id=t.contact_id WHERE t.contact_id IS NOT NULL AND (c.id IS NULL OR c.customer_id IS DISTINCT FROM t.customer_id)",
 'activity_missing_customer':"SELECT t.id,t.customer_id FROM sales_activities t LEFT JOIN customers c ON c.id=t.customer_id WHERE c.id IS NULL",
 'activity_contact_wrong_customer':"SELECT t.id,t.customer_id,t.contact_id,c.customer_id AS contact_customer_id FROM sales_activities t LEFT JOIN contacts c ON c.id=t.contact_id WHERE t.contact_id IS NOT NULL AND (c.id IS NULL OR c.customer_id IS DISTINCT FROM t.customer_id)",
 'activity_opportunity_wrong_customer':"SELECT t.id,t.customer_id,t.opportunity_id,o.customer_id AS opportunity_customer_id FROM sales_activities t LEFT JOIN opportunities o ON o.id=t.opportunity_id WHERE t.opportunity_id IS NOT NULL AND (o.id IS NULL OR o.customer_id IS DISTINCT FROM t.customer_id)",
}


def compare_batch_item(item,records):
    """Compare explicit IDs and original names; never infer row order from sequences."""
    result=item.get('result') or {}
    if result.get('status')!='pg_saved':return {'row':item['row'],'state':'not_saved_or_outcome_unknown'}
    objects=result.get('objects') or {};preview=item.get('preview') or {}
    customer_id=(objects.get('customer') or {}).get('id') or preview.get('customer_id')
    customer=records.get('customer');issues=[];missing=[]
    if customer is None:missing.append('customer')
    elif customer['id']!=customer_id:issues.append('customer_id_mismatch')
    expected_name=(preview.get('customer') or {}).get('customer_name')
    if customer and expected_name and customer['customer_name'].strip()!=expected_name.strip():issues.append('customer_name_changed_or_mismatch')
    for kind in ('contact','opportunity','activity'):
        object_id=(objects.get(kind) or {}).get('id')
        if object_id is None:continue
        record=records.get(kind)
        if record is None:missing.append(kind);continue
        if record['id']!=object_id:issues.append(kind+'_id_mismatch')
        if record['customer_id']!=customer_id:issues.append(kind+'_wrong_customer')
        if kind=='contact':
            expected=(preview.get('contact') or {}).get('contact_name')
            if expected and record['contact_name'].strip()!=expected.strip():issues.append('contact_name_changed_or_mismatch')
    return {'row':item['row'],'customer_id':customer_id,'objects':objects,
            'state':'mismatch_or_changed' if issues else 'cannot_verify_missing_records' if missing else 'consistent',
            'issues':issues,'missing':missing}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--batch-id',type=uuid.UUID)
    p.add_argument('--recent-batches',type=int,default=3)
    p.add_argument('--sample-limit',type=int,default=10)
    args=p.parse_args()
    if not 1<=args.recent_batches<=20 or not 1<=args.sample_limit<=50:p.error('limits out of range')
    with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        cur.execute('SELECT current_database() AS database,current_user AS db_user')
        print(json.dumps({'database':cur.fetchone()},ensure_ascii=False,default=str))
        cur.execute("SELECT conrelid::regclass::text AS table_name,conname,pg_get_constraintdef(oid) AS definition FROM pg_constraint WHERE contype='f' AND conrelid IN ('contacts'::regclass,'opportunities'::regclass,'sales_activities'::regclass) ORDER BY 1,2")
        print(json.dumps({'foreign_keys':cur.fetchall()},ensure_ascii=False))
        for name,sql in CHECKS.items():
            cur.execute('SELECT count(*) AS total FROM ('+sql+') audit')
            count=cur.fetchone()['total'];samples=[]
            if count:
                cur.execute(sql+' ORDER BY t.id LIMIT %s',(args.sample_limit,));samples=cur.fetchall()
            print(json.dumps({'check':name,'mismatched_rows':count,'samples':samples},ensure_ascii=False))
        cur.execute("SELECT to_regclass('crm_intake_batches') AS table_name")
        if not cur.fetchone()['table_name']:
            print('BATCH_TABLE_UNAVAILABLE');return
        cur.execute('SELECT id,state,actor_userid,created_at,items FROM crm_intake_batches '+
                    ('WHERE id=%s ' if args.batch_id else '')+'ORDER BY created_at DESC LIMIT %s',
                    (args.batch_id,args.recent_batches) if args.batch_id else (args.recent_batches,))
        batches=cur.fetchall()
        if not batches:print('NO_MATCHING_BATCH')
        tables={'customer':('customers','id,customer_name'),'contact':('contacts','id,customer_id,contact_name'),
                'opportunity':('opportunities','id,customer_id,contact_id'),'activity':('sales_activities','id,customer_id,contact_id,opportunity_id')}
        for batch in batches:
            print(json.dumps({'batch_id':batch['id'],'state':batch['state'],'actor':batch['actor_userid'],'created_at':batch['created_at']},ensure_ascii=False,default=str))
            for item in batch['items']:
                result=item.get('result') or {};objects=result.get('objects') or {};records={}
                if result.get('status')=='pg_saved':
                    for kind,(table,fields) in tables.items():
                        object_id=(objects.get(kind) or {}).get('id')
                        if kind=='customer':object_id=object_id or item['preview'].get('customer_id')
                        if object_id is not None:
                            cur.execute('SELECT '+fields+' FROM '+table+' WHERE id=%s',(object_id,));records[kind]=cur.fetchone()
                print(json.dumps(compare_batch_item(item,records),ensure_ascii=False,default=str))
    print('READ_ONLY_AUDIT_COMPLETE: consistent relationships do not prove original business identity; compare saved batch inputs too.')

if __name__=='__main__':main()
