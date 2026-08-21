import psycopg

conn = psycopg.connect(
    host="localhost",
    port=5432,
    dbname="utide_crm",
    user="xueweichen"
)

with conn:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO customers (
                customer_code,
                customer_name,
                customer_type,
                country_region,
                source,
                sales_team,
                status,
                expected_purchase_qty_g,
                customer_rating,
                notes
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, customer_code;
            """,
            (
                "CUST-TEST-001",
                "Test Pharma",
                "Pharmaceutical Company",
                "United States",
                "LinkedIn",
                "International Sales",
                "Active",
                200,
                "A",
                "PostgreSQL CRM prototype test"
            )
        )

        result = cur.fetchone()
        print("Customer created:", result)
