CREATE TABLE mail_send_actions (
    id UUID PRIMARY KEY,
    actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    mailbox TEXT NOT NULL,
    draft_id UUID NOT NULL REFERENCES mail_pilot_actions(id),
    snapshot JSONB NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('preview','sending','accepted','failed','outcome_unknown')),
    grant_key TEXT,
    result JSONB,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(actor_userid,grant_key)
);
CREATE INDEX mail_send_owner_draft ON mail_send_actions(actor_userid,mailbox,draft_id);
