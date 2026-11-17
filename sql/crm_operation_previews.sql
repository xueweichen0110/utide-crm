-- Explicit reviewed migration; do not run against an unverified database.
CREATE TABLE IF NOT EXISTS crm_operation_previews (
 token_hash TEXT PRIMARY KEY,
 actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
 salesperson_userid TEXT NOT NULL,
 payload JSONB NOT NULL,
 snapshot_hash TEXT NOT NULL,
 expires_at TIMESTAMPTZ NOT NULL,
 result JSONB,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Rollback code first; preserve this table until pending previews expire and results are audited.
