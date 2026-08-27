import sys
sys.path.insert(0, r"C:\Users\10097\Desktop\cxw-crm-postgresql\utide-crm")

from app.db import get_connection

conn = get_connection()
conn.autocommit = True
cur = conn.cursor()

# Columns referenced by api.py INSERT but missing in sales_activities table
missing = [
    ("ai_summary", "TEXT"),
    ("quote_price", "NUMERIC(14,4)"),
    ("expected_order_currency", "VARCHAR(10)"),
    ("followup_record", "VARCHAR(100)"),
    ("related_followup", "VARCHAR(100)"),
    ("related_sample_application", "VARCHAR(100)"),
    ("related_order", "VARCHAR(100)"),
    ("customer_wecom_record_id", "VARCHAR(100)"),
    ("contact_wecom_record_id", "VARCHAR(100)"),
    ("opportunity_wecom_record_id", "VARCHAR(100)"),
]

for col, typ in missing:
    cur.execute(
        """SELECT 1 FROM information_schema.columns
           WHERE table_name='sales_activities' AND column_name=%s""",
        (col,),
    )
    if cur.fetchone():
        print(f"SKIP {col} (exists)")
    else:
        cur.execute(f"ALTER TABLE sales_activities ADD COLUMN {col} {typ}")
        print(f"ADDED {col} {typ}")

# verify
cur.execute(
    """SELECT column_name FROM information_schema.columns
       WHERE table_name='sales_activities' ORDER BY ordinal_position"""
)
cols = [r[0] for r in cur.fetchall()]
print(f"\ntotal columns: {len(cols)}")
for c in missing:
    print(f"{c}: {'Y' if c in cols else 'N'}")

conn.close()
