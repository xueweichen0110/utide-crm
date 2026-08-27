import sys
sys.path.insert(0, r"C:\Users\10097\Desktop\cxw-crm-postgresql\utide-crm")

from app.db import get_connection

conn = get_connection()
cur = conn.cursor()
cur.execute(
    """SELECT column_name FROM information_schema.columns
       WHERE table_name='sales_activities'
         AND column_name IN (
           'ai_summary','quote_price','expected_order_currency',
           'followup_record','related_followup','related_sample_application',
           'related_order','customer_wecom_record_id',
           'contact_wecom_record_id','opportunity_wecom_record_id')
       ORDER BY column_name"""
)
rows = [r[0] for r in cur.fetchall()]
print("verified columns:", rows)
print("count:", len(rows))
conn.close()
