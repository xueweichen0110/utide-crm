CREATE TABLE IF NOT EXISTS crm_intake_batches (
 id UUID PRIMARY KEY,
 actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
 salesperson_userid TEXT NOT NULL,
 items JSONB NOT NULL,
 scope_hash TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('review','approved','cancelled')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Private task storage; preserve completed results on rollback. No grants changed.

-- Existing unbound previews must be reviewed again, never silently approved.
ALTER TABLE crm_intake_batches ADD COLUMN IF NOT EXISTS scope_hash TEXT;
