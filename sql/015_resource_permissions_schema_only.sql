-- Alternative to 015_resource_permissions.sql: supporting schema ONLY, no users/roles/grants.
-- Requires existing agent_users.wecom_userid with a unique constraint. Verify its DDL first.
BEGIN;
CREATE TABLE IF NOT EXISTS user_resource_permissions (
    wecom_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    resource TEXT NOT NULL CHECK(resource IN ('crm','ai_crm','intelligence') OR resource LIKE 'mail:%'),
    scope TEXT NOT NULL CHECK(scope IN ('read_own','read_all','write_own','write_all','admin')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY(wecom_userid,resource,scope)
);
CREATE TABLE IF NOT EXISTS access_request_nonces (nonce TEXT PRIMARY KEY,expires_at TIMESTAMPTZ NOT NULL);
CREATE INDEX IF NOT EXISTS access_request_nonces_expiry ON access_request_nonces(expires_at);
CREATE TABLE IF NOT EXISTS resource_access_audit (
    id BIGSERIAL PRIMARY KEY,wecom_userid TEXT,resource TEXT NOT NULL,action TEXT NOT NULL,
    outcome TEXT NOT NULL,request_id TEXT NOT NULL,created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS resource_access_audit_user_time ON resource_access_audit(wecom_userid,created_at DESC);
COMMIT;
