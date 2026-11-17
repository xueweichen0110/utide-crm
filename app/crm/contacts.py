"""Existing contacts write logic; caller owns authorization and transaction."""


def write_contact(cur, data, customer_id):
    contact_id = None
    contact_created = False

    if data.contact:

        existing_contact = None

        if data.contact.email:
            cur.execute(
                """
                SELECT id
                FROM contacts
                WHERE LOWER(email) = LOWER(%s) AND customer_id = %s
                LIMIT 1
                """,
                (data.contact.email, customer_id)
            )

            existing_contact = cur.fetchone()

        if not existing_contact:
            cur.execute(
                """
                SELECT id
                FROM contacts
                WHERE
                    customer_id = %s
                    AND LOWER(contact_name) = LOWER(%s)
                LIMIT 1
                """,
                (
                    customer_id,
                    data.contact.contact_name
                )
            )

            existing_contact = cur.fetchone()

        if existing_contact:
            contact_id = existing_contact[0]

        else:
            cur.execute(
                """
                INSERT INTO contacts (
                    customer_id,
                    contact_name,
                    position,
                    department,
                    email,
                    phone,
                    notes,
                    whatsapp,
                    linkedin_url,
                    preferred_contact_channel,
                    status,
                    salesperson_userid,
                    salesperson_name,
                    sync_status
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, 'pending'
                )
                RETURNING id
                """,
                (
                    customer_id,
                    data.contact.contact_name,
                    data.contact.position,
                    data.contact.department,
                    data.contact.email,
                    data.contact.phone,
                    data.contact.notes,
                    data.contact.whatsapp,
                    data.contact.linkedin_url,
                    data.contact.preferred_contact_channel,
                    data.contact.status,
                    data.actor.wecom_userid,
                    data.actor.display_name
                )
            )

            contact_id = cur.fetchone()[0]

            db_contact_code = f"DBCONT-{contact_id:06d}"

            cur.execute(
                """
                UPDATE contacts
                SET db_contact_code = %s
                WHERE id = %s
                """,
                (
                    db_contact_code,
                    contact_id
                )
            )

            contact_created = True
    return contact_id, contact_created
