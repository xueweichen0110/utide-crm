BEGIN;

ALTER TABLE lead_screening_results
    ADD COLUMN IF NOT EXISTS ai_priority_score NUMERIC(5,2),
    ADD COLUMN IF NOT EXISTS ai_closed_customer_similarity VARCHAR(20),
    ADD COLUMN IF NOT EXISTS ai_similar_customer_archetype VARCHAR(50),
    ADD COLUMN IF NOT EXISTS ai_similarity_reasons TEXT,
    ADD COLUMN IF NOT EXISTS ai_channel_role VARCHAR(30),
    ADD COLUMN IF NOT EXISTS ai_recommended_outreach_angle TEXT,
    ADD COLUMN IF NOT EXISTS outreach_status VARCHAR(30) DEFAULT 'not_contacted',
    ADD COLUMN IF NOT EXISTS outreach_channel VARCHAR(30),
    ADD COLUMN IF NOT EXISTS contacted_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS responded_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS response_sentiment VARCHAR(20),
    ADD COLUMN IF NOT EXISTS qualified_response BOOLEAN,
    ADD COLUMN IF NOT EXISTS outcome_notes TEXT;

ALTER TABLE lead_screening_results
    DROP CONSTRAINT IF EXISTS lead_screening_results_ai_priority_score_check,
    ADD CONSTRAINT lead_screening_results_ai_priority_score_check
        CHECK (ai_priority_score BETWEEN 0 AND 100),
    DROP CONSTRAINT IF EXISTS lead_screening_results_outreach_status_check,
    ADD CONSTRAINT lead_screening_results_outreach_status_check
        CHECK (
            outreach_status IN (
                'not_contacted', 'contacted', 'replied', 'no_reply'
            )
        ),
    DROP CONSTRAINT IF EXISTS lead_screening_results_response_sentiment_check,
    ADD CONSTRAINT lead_screening_results_response_sentiment_check
        CHECK (
            response_sentiment IS NULL
            OR response_sentiment IN ('positive', 'neutral', 'negative')
        );

CREATE INDEX IF NOT EXISTS lead_screening_results_prompt_version_idx
    ON lead_screening_results (prompt_version);

CREATE INDEX IF NOT EXISTS lead_screening_results_outreach_status_idx
    ON lead_screening_results (outreach_status);

COMMIT;
