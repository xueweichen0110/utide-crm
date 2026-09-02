BEGIN;

ALTER TABLE lead_screening_results
    ADD COLUMN IF NOT EXISTS customer_candidate_id BIGINT
        REFERENCES customer_candidates(id);

CREATE UNIQUE INDEX IF NOT EXISTS
    lead_screening_results_customer_candidate_uidx
    ON lead_screening_results (customer_candidate_id)
    WHERE customer_candidate_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS
    customer_candidates_qualification_status_idx
    ON customer_candidates (qualification_status);

COMMIT;
