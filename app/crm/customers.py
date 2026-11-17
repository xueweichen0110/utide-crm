"""Existing customers write logic; caller owns authorization and transaction."""


def write_customer(cur, data, principal):
    from app.leads.store import guard_customer_creation
    resolved_customer=guard_customer_creation(cur,principal,data.customer.customer_name,
                                           data.contact.email if data.contact else '')
    matches=[]
    if resolved_customer is not None:
        cur.execute('SELECT id,salesperson_userid FROM customers WHERE id=%s FOR UPDATE',(resolved_customer,))
        matches=cur.fetchall()
    for match in matches:
        principal.require('crm', 'write', match[1])
    row = matches[0] if matches else None

    if row:
        customer_id = row[0]
        customer_created = False

    else:
        cur.execute(
            """
            INSERT INTO customers (
                customer_name,
                customer_type,
                country_region,
                state,
                city,
                source,
                status,
                notes,
                expected_purchase_qty_g,
                purchase_frequency,
                salesperson_userid,
                salesperson_name,
                sync_status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending')
            RETURNING id
            """,
            (
            data.customer.customer_name,
            data.customer.customer_type,
            data.customer.country_region,
            data.customer.state,
            data.customer.city,
            data.customer.source,
            data.customer.status,
            data.customer.notes,
            data.customer.expected_purchase_qty_g,
            data.customer.purchase_frequency,
            data.actor.wecom_userid,
            data.actor.display_name
            )
        )

        customer_id = cur.fetchone()[0]

        db_customer_code = f"DBCUST-{customer_id:06d}"

        cur.execute(
            """
            UPDATE customers
            SET db_customer_code = %s
            WHERE id = %s
            """,
            (
                db_customer_code,
                customer_id
            )
        )

        customer_created = True
    return customer_id, customer_created
