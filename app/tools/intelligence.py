from app.db import get_connection


def search_intelligence(
    product_name: str = None,
    company_name: str = None,
    signal_category: str = None,
    signal_source: str = None,
    jurisdiction: str = None,
    limit: int = 20,
):
    """
    Read-only search over lead_signals.
    """

    conditions = []
    params = []

    if product_name:
        conditions.append(
            "product_name ILIKE %s"
        )
        params.append(
            f"%{product_name}%"
        )

    if company_name:
        conditions.append(
            "company_name ILIKE %s"
        )
        params.append(
            f"%{company_name}%"
        )

    if signal_category:
        conditions.append(
            "signal_category = %s"
        )
        params.append(
            signal_category
        )

    if signal_source:
        conditions.append(
            "signal_source = %s"
        )
        params.append(
            signal_source
        )

    if jurisdiction:
        conditions.append(
            "jurisdiction = %s"
        )
        params.append(
            jurisdiction
        )

    where_sql = ""

    if conditions:
        where_sql = (
            "WHERE "
            + " AND ".join(conditions)
        )

    sql = f"""
        SELECT
            id,
            product_name,
            company_name,
            signal_category,
            signal_type,
            signal_source,
            jurisdiction,
            source_record_id,
            evidence,
            lead_score,
            customer_fit_score,
            priority_level,
            source_url,
            is_new,
            is_reviewed,
            is_customer_candidate,
            created_at,
            updated_at
        FROM lead_signals
        {where_sql}
        ORDER BY updated_at DESC, id DESC
        LIMIT %s
    """

    params.append(
        min(max(limit, 1), 100)
    )

    conn = get_connection()

    try:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                params,
            )

            columns = [
                desc[0]
                for desc in cur.description
            ]

            rows = cur.fetchall()

            results = [
                dict(zip(columns, row))
                for row in rows
            ]

        return results

    finally:
        conn.close()
