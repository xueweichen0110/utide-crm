from app.db import get_connection


REPORT_QUERY = """
SELECT
    COALESCE(prompt_version, 'unknown') AS prompt_version,
    COUNT(*) AS screened,
    COUNT(*) FILTER (WHERE reviewed_at IS NOT NULL) AS reviewed,
    COUNT(*) FILTER (
        WHERE LOWER(COALESCE(ai_judgment_correct, '')) IN (
            'yes', 'correct', 'true', '是', '正确'
        )
    ) AS ai_accepted,
    COUNT(*) FILTER (WHERE should_enter_crm IS TRUE) AS enter_crm,
    COUNT(*) FILTER (
        WHERE outreach_status IN ('contacted', 'replied', 'no_reply')
    ) AS contacted,
    COUNT(*) FILTER (WHERE outreach_status = 'replied') AS replied,
    COUNT(*) FILTER (WHERE qualified_response IS TRUE) AS qualified_replies,
    COUNT(*) FILTER (WHERE response_sentiment = 'positive') AS positive_replies,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE LOWER(COALESCE(ai_judgment_correct, '')) IN (
                'yes', 'correct', 'true', '是', '正确'
            )
        )
        / NULLIF(COUNT(*) FILTER (WHERE reviewed_at IS NOT NULL), 0),
        1
    ) AS ai_acceptance_rate_pct,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE should_enter_crm IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE reviewed_at IS NOT NULL), 0),
        1
    ) AS enter_crm_rate_pct,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE outreach_status = 'replied')
        / NULLIF(
            COUNT(*) FILTER (
                WHERE outreach_status IN ('contacted', 'replied', 'no_reply')
            ),
            0
        ),
        1
    ) AS reply_rate_pct,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE qualified_response IS TRUE)
        / NULLIF(
            COUNT(*) FILTER (
                WHERE outreach_status IN ('contacted', 'replied', 'no_reply')
            ),
            0
        ),
        1
    ) AS qualified_reply_rate_pct
FROM lead_screening_results
GROUP BY COALESCE(prompt_version, 'unknown')
ORDER BY prompt_version;
"""


def main():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(REPORT_QUERY)
            rows = cur.fetchall()
            headers = [column.name for column in cur.description]

    print(" | ".join(headers))
    print("-" * 120)
    for row in rows:
        print(" | ".join("" if value is None else str(value) for value in row))


if __name__ == "__main__":
    main()
