BEGIN;

CREATE TABLE IF NOT EXISTS agent_users (
    wecom_userid TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    crm_salesperson_userid TEXT,
    job_title TEXT,
    role TEXT NOT NULL CHECK (role IN ('admin', 'manager', 'sales', 'intelligence')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS agent_audit_log (
    id BIGSERIAL PRIMARY KEY,
    wecom_userid TEXT,
    command_text TEXT,
    result_type TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_agent_audit_log_user_time
    ON agent_audit_log (wecom_userid, created_at DESC);

INSERT INTO agent_users (
    wecom_userid, display_name, crm_salesperson_userid, job_title, role, is_active
) VALUES (
    'QiGang', '漆刚', 'QiGang', '销售总监', 'admin', TRUE
)
ON CONFLICT (wecom_userid) DO UPDATE SET
    display_name = EXCLUDED.display_name,
    crm_salesperson_userid = EXCLUDED.crm_salesperson_userid,
    job_title = EXCLUDED.job_title,
    role = EXCLUDED.role,
    is_active = EXCLUDED.is_active,
    updated_at = NOW();

COMMIT;
