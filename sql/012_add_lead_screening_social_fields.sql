BEGIN;

ALTER TABLE lead_screening_results
    ADD COLUMN IF NOT EXISTS contact_whatsapp TEXT,
    ADD COLUMN IF NOT EXISTS linkedin_url TEXT;

COMMIT;
