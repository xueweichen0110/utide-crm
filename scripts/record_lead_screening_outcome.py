import argparse

from app.db import get_connection


def main():
    parser = argparse.ArgumentParser(
        description="Record outreach and reply outcomes for a screened lead."
    )
    parser.add_argument("--screening-id", required=True)
    parser.add_argument(
        "--status",
        required=True,
        choices=["not_contacted", "contacted", "replied", "no_reply"],
    )
    parser.add_argument(
        "--channel",
        choices=["email", "linkedin", "phone", "other"],
    )
    parser.add_argument(
        "--sentiment",
        choices=["positive", "neutral", "negative"],
    )
    qualified = parser.add_mutually_exclusive_group()
    qualified.add_argument(
        "--qualified-response",
        dest="qualified_response",
        action="store_true",
    )
    qualified.add_argument(
        "--not-qualified-response",
        dest="qualified_response",
        action="store_false",
    )
    parser.set_defaults(qualified_response=None)
    parser.add_argument("--notes")
    args = parser.parse_args()

    if args.status == "replied" and not args.sentiment:
        parser.error("--sentiment is required when --status=replied")
    if args.status != "replied" and args.qualified_response is True:
        parser.error("A qualified response requires --status=replied")

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE lead_screening_results
                SET outreach_status = %s,
                    outreach_channel = COALESCE(%s, outreach_channel),
                    contacted_at = CASE
                        WHEN %s IN ('contacted', 'replied', 'no_reply')
                            THEN COALESCE(contacted_at, CURRENT_TIMESTAMP)
                        ELSE contacted_at
                    END,
                    responded_at = CASE
                        WHEN %s = 'replied'
                            THEN COALESCE(responded_at, CURRENT_TIMESTAMP)
                        ELSE responded_at
                    END,
                    response_sentiment = %s,
                    qualified_response = %s,
                    outcome_notes = COALESCE(%s, outcome_notes),
                    sync_status = 'pending',
                    updated_at = CURRENT_TIMESTAMP
                WHERE screening_id = %s
                RETURNING screening_id, outreach_status,
                          response_sentiment, qualified_response
                """,
                (
                    args.status,
                    args.channel,
                    args.status,
                    args.status,
                    args.sentiment,
                    args.qualified_response,
                    args.notes,
                    args.screening_id,
                ),
            )
            row = cur.fetchone()

        if not row:
            raise RuntimeError(
                f"Screening result not found: {args.screening_id}"
            )
        conn.commit()

    print(
        f"Updated {row[0]}: status={row[1]}, "
        f"sentiment={row[2]}, qualified_response={row[3]}"
    )


if __name__ == "__main__":
    main()
