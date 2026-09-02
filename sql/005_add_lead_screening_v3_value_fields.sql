BEGIN;

ALTER TABLE lead_screening_results
    ADD COLUMN IF NOT EXISTS ai_high_value_customer_similarity VARCHAR(20),
    ADD COLUMN IF NOT EXISTS ai_expected_value_band VARCHAR(20),
    ADD COLUMN IF NOT EXISTS ai_repeat_purchase_potential VARCHAR(20),
    ADD COLUMN IF NOT EXISTS ai_channel_value_potential VARCHAR(20),
    ADD COLUMN IF NOT EXISTS ai_end_customer_value_potential VARCHAR(20),
    ADD COLUMN IF NOT EXISTS ai_value_potential_score NUMERIC(5,2),
    ADD COLUMN IF NOT EXISTS ai_value_reasons TEXT,
    ADD COLUMN IF NOT EXISTS ai_attribution_confidence VARCHAR(20);

ALTER TABLE lead_screening_results
    DROP CONSTRAINT IF EXISTS lead_screening_results_value_score_check,
    ADD CONSTRAINT lead_screening_results_value_score_check
        CHECK (ai_value_potential_score BETWEEN 0 AND 100);

COMMIT;
