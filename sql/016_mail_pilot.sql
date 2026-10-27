-- Adapt the user's existing customer_email_interactions; no duplicate mail-body table.
-- Apply explicitly to a backed-up TEST DB. No employee grants or legacy ownership guesses.
-- Review external consumers of UNIQUE(message_id) before removing that constraint.
BEGIN;
DO $$ BEGIN
    IF to_regclass('customer_email_interactions') IS NULL THEN
        RAISE EXCEPTION 'Existing customer_email_interactions is required; verify its DDL first';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_class WHERE oid=to_regclass('mail_pilot_messages') AND relkind<>'v') THEN
        RAISE EXCEPTION 'An earlier mail_pilot_messages table exists; reconcile its data before this migration';
    END IF;
END $$;

ALTER TABLE customer_email_interactions
    ALTER COLUMN message_id DROP NOT NULL,
    DROP CONSTRAINT IF EXISTS customer_email_interactions_message_id_key,
    ADD COLUMN IF NOT EXISTS actor_userid TEXT REFERENCES agent_users(wecom_userid),
    ADD COLUMN IF NOT EXISTS folder TEXT,
    ADD COLUMN IF NOT EXISTS uidvalidity BIGINT,
    ADD COLUMN IF NOT EXISTS uid BIGINT,
    ADD COLUMN IF NOT EXISTS logical_key TEXT,
    ADD COLUMN IF NOT EXISTS refs JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS event_kind TEXT,
    ADD COLUMN IF NOT EXISTS ingest_mode TEXT CHECK(ingest_mode IN ('backfill','live')),
    ADD COLUMN IF NOT EXISTS lead_id BIGINT REFERENCES lead_screening_results(id),
    ADD COLUMN IF NOT EXISTS match_status TEXT NOT NULL DEFAULT 'unmatched';

CREATE UNIQUE INDEX IF NOT EXISTS cei_pilot_uid_key
    ON customer_email_interactions(actor_userid,mailbox,folder,uidvalidity,uid);
CREATE INDEX IF NOT EXISTS cei_pilot_owner_idx ON customer_email_interactions(actor_userid,mailbox,id DESC);
CREATE INDEX IF NOT EXISTS cei_pilot_mid_idx ON customer_email_interactions(actor_userid,mailbox,message_id);

-- Compatibility projection only: this VIEW stores no second copy of mail bodies.
-- Unattributed legacy rows are deliberately not exposed to sales agents.
CREATE OR REPLACE VIEW mail_pilot_messages AS
SELECT id,actor_userid,mailbox,folder,uidvalidity,uid,message_id,logical_key,
    CASE direction WHEN 'inbound' THEN 'received' WHEN 'outbound' THEN 'sent' END AS direction,
    COALESCE(sender_email,'') AS sender,COALESCE(recipient_emails,'{}'::text[]) AS recipients,
    COALESCE(subject,'') AS subject,COALESCE(body_text,'') AS body,refs,
    COALESCE(CASE direction WHEN 'outbound' THEN sent_at ELSE received_at END,created_at) AS occurred_at,
    event_kind,ingest_mode,lead_id,customer_id,match_status,created_at
FROM customer_email_interactions WHERE actor_userid IS NOT NULL;

CREATE TABLE IF NOT EXISTS mail_pilot_sync (
    actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid), mailbox TEXT NOT NULL,
    folder TEXT NOT NULL, uidvalidity BIGINT, last_uid BIGINT NOT NULL DEFAULT 0,
    since_date DATE, backfill BOOLEAN NOT NULL DEFAULT TRUE, requested BOOLEAN NOT NULL DEFAULT TRUE,
    synced_at TIMESTAMPTZ, last_error TEXT, PRIMARY KEY(actor_userid,mailbox,folder)
);
CREATE TABLE IF NOT EXISTS mail_pilot_actions (
    id UUID PRIMARY KEY, actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    mailbox TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE, dedupe_hash TEXT NOT NULL,
    payload JSONB NOT NULL, target_hash TEXT NOT NULL, expires_at TIMESTAMPTZ NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','creating','draft_created','outcome_unknown','cancelled','failed')),
    result TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(actor_userid,mailbox,dedupe_hash)
);
COMMIT;
