from __future__ import annotations

from app.db import get_connection


def product_names(value):
    if not value:
        return []
    if isinstance(value, list):
        items = value
    else:
        items = str(value).strip("{}").split(",")
    return [str(item).strip().strip('"') for item in items if str(item).strip()]


def make_draft(row):
    company = row["company_name"].strip()
    contact = (row.get("contact_name") or "").strip()
    greeting = f"Dear {contact}," if contact else f"Dear {company} Team,"
    products = product_names(row.get("ai_exact_product_match"))
    archetype = (row.get("ai_similar_customer_archetype") or "").strip()

    if products:
        product_text = " and ".join(products[:2])
        subject = f"{product_text} API supply support for {company}"
        context = (
            f"I am reaching out after reviewing public information about "
            f"{company}'s work involving {product_text}."
        )
    elif archetype == "Compounding":
        subject = f"Peptide API supply options for {company}"
        context = (
            f"I am reaching out to explore whether {company} currently "
            "evaluates peptide APIs or other specialty bulk ingredients for "
            "its compounding activities."
        )
    else:
        subject = f"Exploring peptide supply support for {company}"
        context = (
            f"I am reaching out to explore whether {company} has current or "
            "upcoming peptide API sourcing or development requirements."
        )

    body = f"""{greeting}

I’m Selah Chen from Guizhou Utide Biotechnology. {context}

Utide manufactures peptide APIs and supports customers with quality documentation, batch consistency, flexible quantities, and development-to-commercial supply. We would be glad to learn more about your current sourcing priorities and provide relevant product and quality information.

If you are not the appropriate contact for API sourcing, could you please direct me to the relevant procurement, formulation, CMC, or supply-chain colleague?

Best regards,"""
    return subject, body


def main():
    with get_connection() as conn:
        from psycopg.rows import dict_row

        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT result.*
                FROM lead_screening_results AS result
                WHERE result.ai_lead_tier = 'B'
                  AND NOT EXISTS (
                      SELECT 1
                      FROM wecom_customer_snapshot AS customer
                      WHERE customer.normalized_customer_name = REGEXP_REPLACE(
                          LOWER(BTRIM(result.company_name)),
                          '[^[:alnum:]]+', '', 'g'
                      )
                  )
                ORDER BY result.id
                """
            )
            rows = cur.fetchall()

        with conn.cursor() as cur:
            for row in rows:
                subject, body = make_draft(row)
                cur.execute(
                    """
                    UPDATE lead_screening_results
                    SET ai_outreach_email_subject = %s,
                        ai_outreach_email_body = %s,
                        sync_status = 'pending',
                        sync_error = NULL,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = %s
                    """,
                    (subject, body, row["id"]),
                )
        conn.commit()
    print(f"Generated {len(rows)} safe B-tier email drafts")


if __name__ == "__main__":
    main()
