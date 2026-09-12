BEGIN;
ALTER TABLE lead_screening_results
    ADD COLUMN IF NOT EXISTS outreach_segment TEXT,
    ADD COLUMN IF NOT EXISTS email_send_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS email_delivery_status TEXT NOT NULL DEFAULT 'unknown',
    ADD COLUMN IF NOT EXISTS email_reply_status TEXT NOT NULL DEFAULT 'unknown',
    ADD COLUMN IF NOT EXISTS last_email_sent_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS next_action TEXT,
    ADD COLUMN IF NOT EXISTS next_followup_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS outreach_owner_userid TEXT,
    ADD COLUMN IF NOT EXISTS do_not_contact BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS contact_source_url TEXT,
    ADD COLUMN IF NOT EXISTS outreach_campaign TEXT NOT NULL DEFAULT 'default';

-- Internal audit ledger, not a third WeCom table. No message bodies or secrets.
CREATE TABLE IF NOT EXISTS outreach_email_events (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL REFERENCES lead_screening_results(id),
    mailbox TEXT NOT NULL,
    message_id TEXT NOT NULL,
    event_kind TEXT NOT NULL CHECK (event_kind IN
        ('sent', 'reply_unreviewed', 'auto_reply', 'failure_notice')),
    occurred_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (mailbox, message_id, lead_id)
);
CREATE INDEX IF NOT EXISTS outreach_email_events_lead_idx
    ON outreach_email_events (lead_id, occurred_at);
CREATE INDEX IF NOT EXISTS outreach_followup_idx
    ON lead_screening_results (next_followup_at) WHERE NOT do_not_contact;
-- Do not infer delivery or human replies from legacy flags.
COMMIT;
