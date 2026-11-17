CREATE TABLE mail_send_batches (
    id UUID PRIMARY KEY,
    actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    mailbox TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    approval_hash TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    source_batch_id UUID,
    items JSONB NOT NULL CHECK(jsonb_typeof(items)='array'),
    state TEXT NOT NULL CHECK(state IN ('review','blocked','queued','running','paused','completed','cancelled')),
    reason TEXT NOT NULL DEFAULT '',
    grant_key TEXT,
    expires_at TIMESTAMPTZ NOT NULL,
    deadline TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(actor_userid,grant_key)
);
CREATE INDEX mail_send_batches_owner ON mail_send_batches(actor_userid,mailbox,created_at);

CREATE INDEX mail_send_batches_request ON mail_send_batches(actor_userid,mailbox,request_hash);
