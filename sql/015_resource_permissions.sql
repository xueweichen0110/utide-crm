BEGIN;
CREATE TABLE IF NOT EXISTS user_resource_permissions (
    wecom_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    resource TEXT NOT NULL CHECK (resource IN ('crm','ai_crm','intelligence') OR resource LIKE 'mail:%'),
    scope TEXT NOT NULL CHECK (scope IN ('read_own','read_all','write_own','write_all','admin')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (wecom_userid, resource, scope)
);
CREATE TABLE IF NOT EXISTS access_request_nonces (
    nonce TEXT PRIMARY KEY,
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS access_request_nonces_expiry ON access_request_nonces(expires_at);
CREATE TABLE IF NOT EXISTS resource_access_audit (
    id BIGSERIAL PRIMARY KEY,
    wecom_userid TEXT,
    resource TEXT NOT NULL,
    action TEXT NOT NULL,
    outcome TEXT NOT NULL,
    request_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS resource_access_audit_user_time ON resource_access_audit(wecom_userid,created_at DESC);
-- Existing agent_users is the app_users equivalent; do not duplicate identities.
INSERT INTO agent_users(wecom_userid,display_name,crm_salesperson_userid,role)
VALUES ('cxw','Xuewei','cxw','admin'), ('QiGang','qigang','QiGang','admin'), ('WangRenYou','WangRenYou',NULL,'admin')
ON CONFLICT (wecom_userid) DO UPDATE SET role='admin',updated_at=NOW();
INSERT INTO user_resource_permissions(wecom_userid,resource,scope)
SELECT wecom_userid, r, 'admin' FROM agent_users
CROSS JOIN unnest(ARRAY['crm','ai_crm','intelligence']) r
WHERE wecom_userid IN ('cxw','QiGang','WangRenYou')
ON CONFLICT DO NOTHING;
-- Mailbox permissions never follow from CRM admin status.
INSERT INTO user_resource_permissions(wecom_userid,resource,scope)
VALUES ('QiGang','mail:qigang@utidebio.com','read_own'),
       ('QiGang','mail:qigang@utidebio.com','write_own'),
       ('WangRenYou','mail:michael@utidebio.com','read_own'),
       ('WangRenYou','mail:michael@utidebio.com','write_own')
ON CONFLICT DO NOTHING;
-- Sales retain ownership scoping. AI pool access is an independent read grant.
INSERT INTO user_resource_permissions(wecom_userid,resource,scope)
SELECT wecom_userid, r, s FROM agent_users
CROSS JOIN (VALUES ('crm','read_own'),('crm','write_own'),('ai_crm','read_all')) AS p(r,s)
WHERE role='sales' ON CONFLICT DO NOTHING;
COMMIT;
