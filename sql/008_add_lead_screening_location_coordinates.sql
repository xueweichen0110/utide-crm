BEGIN;

ALTER TABLE lead_screening_results
    ADD COLUMN IF NOT EXISTS company_latitude NUMERIC(10,7),
    ADD COLUMN IF NOT EXISTS company_longitude NUMERIC(10,7);

UPDATE lead_screening_results AS result
SET company_latitude = candidate.latitude,
    company_longitude = candidate.longitude,
    updated_at = CURRENT_TIMESTAMP
FROM customer_candidates AS candidate
WHERE candidate.id = result.customer_candidate_id
  AND candidate.latitude IS NOT NULL
  AND candidate.longitude IS NOT NULL;

COMMIT;
