BEGIN;

ALTER TABLE lead_screening_results
    ADD COLUMN IF NOT EXISTS contact_name TEXT,
    ADD COLUMN IF NOT EXISTS contact_email TEXT,
    ADD COLUMN IF NOT EXISTS contact_phone TEXT,
    ADD COLUMN IF NOT EXISTS company_website TEXT,
    ADD COLUMN IF NOT EXISTS company_address TEXT,
    ADD COLUMN IF NOT EXISTS ai_outreach_email_subject TEXT,
    ADD COLUMN IF NOT EXISTS ai_outreach_email_body TEXT;

COMMIT;
