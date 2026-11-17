BEGIN;
-- Follow-up schedule per mailbox+recipient, driven from synced outbound sends and replies.
CREATE TABLE IF NOT EXISTS mail_followups (
    actor_userid TEXT NOT NULL,
    mailbox TEXT NOT NULL,
    recipient_email TEXT NOT NULL,
    company_name TEXT NOT NULL DEFAULT '',
    last_sent_at TIMESTAMPTZ NOT NULL,
    last_outbound_message_id TEXT,
    stage TEXT NOT NULL DEFAULT 'sent'
        CHECK (stage IN ('sent','d4_due','d10_due','paused','closed')),
    last_brief_at TIMESTAMPTZ,
    last_reply_at TIMESTAMPTZ,
    followed_up_at TIMESTAMPTZ,
    closed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (mailbox, recipient_email)
);
CREATE INDEX IF NOT EXISTS mail_followups_due_idx ON mail_followups (stage, last_sent_at);
COMMIT;