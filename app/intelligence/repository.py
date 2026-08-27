import json

def save_lead_signal(
    conn,
    signal: dict,
):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO lead_signals (
                product_name,
                company_name,
                signal_type,
                signal_source,
                source_record_id,
                source_url,
                evidence,

                sponsor_class,
                study_status,
                product_is_intervention,
                trial_has_us_location,
                intervention_names,

                lead_score,
                priority_level
            )
            VALUES (
                %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s, %s,
                %s::jsonb,
                %s, %s
            )

            ON CONFLICT (
                product_name,
                company_name,
                signal_source,
                source_record_id
            )
            DO UPDATE SET

                evidence =
                    EXCLUDED.evidence,

                sponsor_class =
                    EXCLUDED.sponsor_class,

                study_status =
                    EXCLUDED.study_status,

                product_is_intervention =
                    EXCLUDED.product_is_intervention,

                trial_has_us_location =
                    EXCLUDED.trial_has_us_location,

                intervention_names =
                    EXCLUDED.intervention_names,

                lead_score =
                    EXCLUDED.lead_score,

                priority_level =
                    EXCLUDED.priority_level,

                updated_at =
                    CURRENT_TIMESTAMP

            RETURNING id
            """,
            (
                signal["product_name"],
                signal["company_name"],
                signal["signal_type"],
                signal["signal_source"],

                signal.get(
                    "source_record_id"
                ),

                signal.get(
                    "source_url"
                ),

                signal.get(
                    "evidence"
                ),

                signal.get(
                    "sponsor_class"
                ),

                signal.get(
                    "study_status"
                ),

                signal.get(
                    "product_is_intervention"
                ),

                signal.get(
                    "trial_has_us_location"
                ),

                json.dumps(
                    signal.get(
                        "intervention_names",
                        []
                    )
                ),

                signal.get(
                    "lead_score"
                ),

                signal.get(
                    "priority_level"
                ),
            ),
        )

        result = cur.fetchone()

    conn.commit()

    return (
        result[0]
        if result
        else None
    )