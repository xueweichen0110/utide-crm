-- Apply explicitly to the intended isolated environment after backup; no grants or business data changes.
CREATE TABLE IF NOT EXISTS crm_lead_registration_previews (
 token_hash TEXT PRIMARY KEY,
 actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
 salesperson_userid TEXT NOT NULL,
 payload JSONB NOT NULL,
 expires_at TIMESTAMPTZ NOT NULL,
 result JSONB,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Rollback only after pending previews expire: DROP TABLE crm_lead_registration_previews;

-- Required by deterministic fuzzy shortlisting. Run explicitly after DBA preflight.
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX IF NOT EXISTS crm_customer_duplicate_trgm ON customers USING gin (LOWER(customer_name) gin_trgm_ops);
CREATE INDEX IF NOT EXISTS crm_lead_duplicate_trgm ON leads USING gin (name_key gin_trgm_ops);
-- Keep extension on rollback if other consumers use it. Drop only these indexes if needed.
