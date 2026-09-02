BEGIN;

ALTER TABLE lead_screening_results
    ADD COLUMN IF NOT EXISTS outbound_email_message_id TEXT,
    ADD COLUMN IF NOT EXISTS reply_email_message_id TEXT,
    ADD COLUMN IF NOT EXISTS email_last_checked_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS lead_screening_results_outbound_message_idx
    ON lead_screening_results (outbound_email_message_id)
    WHERE outbound_email_message_id IS NOT NULL;

COMMIT;
