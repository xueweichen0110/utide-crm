-- Disposable development fixture, NOT a production migration or schema baseline.
\set ON_ERROR_STOP on
DO $$ BEGIN
    IF current_database() <> 'utide_dev' THEN
        RAISE EXCEPTION 'Development fixture requires database utide_dev';
    END IF;
END $$;
\i /workspace/database/schema.sql
SET search_path TO public;

-- Fields consumed by current API but absent from the historical schema dump.
ALTER TABLE customers ADD COLUMN city TEXT;
ALTER TABLE contacts
    ADD COLUMN whatsapp TEXT, ADD COLUMN linkedin_url TEXT,
    ADD COLUMN preferred_contact_channel TEXT, ADD COLUMN status TEXT;
ALTER TABLE opportunities
    ADD COLUMN customer_supply_chain_role TEXT, ADD COLUMN purchase_source TEXT,
    ADD COLUMN purchase_specifications TEXT, ADD COLUMN unit TEXT,
    ADD COLUMN core_quality_kpi TEXT;
ALTER TABLE sales_activities
    ADD COLUMN subject TEXT, ADD COLUMN demand_unit TEXT,
    ADD COLUMN target_unit_price NUMERIC, ADD COLUMN target_price_currency TEXT,
    ADD COLUMN is_quoted BOOLEAN, ADD COLUMN quoted_unit_price NUMERIC,
    ADD COLUMN quote_currency TEXT, ADD COLUMN estimated_deal_amount NUMERIC,
    ADD COLUMN estimated_deal_currency TEXT, ADD COLUMN main_competitor TEXT,
    ADD COLUMN lost_reason TEXT, ADD COLUMN pause_reason TEXT,
    ADD COLUMN duration_minutes INTEGER, ADD COLUMN is_sample_sent BOOLEAN,
    ADD COLUMN notes TEXT;

CREATE TABLE agent_users (
    wecom_userid TEXT PRIMARY KEY, display_name TEXT NOT NULL,
    crm_salesperson_userid TEXT, job_title TEXT, role TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE agent_audit_log (
    id BIGSERIAL PRIMARY KEY, wecom_userid TEXT, command_text TEXT,
    result_type TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE user_resource_permissions (
    wecom_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    resource TEXT NOT NULL, scope TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), PRIMARY KEY (wecom_userid,resource,scope)
);
CREATE TABLE access_request_nonces (nonce TEXT PRIMARY KEY, expires_at TIMESTAMPTZ NOT NULL);
CREATE TABLE resource_access_audit (
    id BIGSERIAL PRIMARY KEY, wecom_userid TEXT, resource TEXT NOT NULL,
    action TEXT NOT NULL, outcome TEXT NOT NULL, request_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Minimal AI pool for lookup/ownership/mail tests; not a live schema replacement.
CREATE TABLE lead_screening_results (
    id BIGSERIAL PRIMARY KEY, screening_id TEXT UNIQUE NOT NULL,
    company_name TEXT NOT NULL, ai_lead_tier TEXT, contact_name TEXT, contact_email TEXT,
    outreach_owner_userid TEXT, do_not_contact BOOLEAN NOT NULL DEFAULT FALSE,
    next_action TEXT, next_followup_at TIMESTAMPTZ,
    email_delivery_status TEXT DEFAULT 'unknown', email_reply_status TEXT DEFAULT 'unknown',
    outreach_status TEXT DEFAULT 'not_contacted', responded_at TIMESTAMPTZ,
    email_send_count INTEGER NOT NULL DEFAULT 0, contacted_at TIMESTAMPTZ,
    last_email_sent_at TIMESTAMPTZ, outbound_email_message_id TEXT, email_last_checked_at TIMESTAMPTZ,
    response_sentiment TEXT, qualified_response BOOLEAN,
    sync_status TEXT DEFAULT 'pending', updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE outreach_email_events (
    id BIGSERIAL PRIMARY KEY, lead_id BIGINT NOT NULL REFERENCES lead_screening_results(id),
    mailbox TEXT NOT NULL, message_id TEXT NOT NULL,
    event_kind TEXT NOT NULL CHECK(event_kind IN ('sent','reply_unreviewed','auto_reply','failure_notice')),
    occurred_at TIMESTAMPTZ NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(mailbox,message_id,lead_id)
);
\i /workspace/dev/customer_email_interactions.sql
\i /workspace/sql/016_mail_pilot.sql

INSERT INTO agent_users(wecom_userid,display_name,crm_salesperson_userid,role)
VALUES ('dev-sales-a','Development Sales A','dev-owner-a','sales'),
       ('dev-sales-b','Development Sales B','dev-owner-b','sales');
INSERT INTO user_resource_permissions(wecom_userid,resource,scope)
SELECT u.wecom_userid,p.resource,p.scope FROM agent_users u
CROSS JOIN (VALUES ('crm','read_own'),('crm','write_own'),('ai_crm','read_own'),('ai_crm','write_own')) p(resource,scope);
INSERT INTO user_resource_permissions(wecom_userid,resource,scope)
SELECT u,p.resource,s.scope FROM (VALUES ('dev-sales-a','mail:a@example.test'),('dev-sales-b','mail:b@example.test')) p(u,resource)
CROSS JOIN (VALUES ('read_own'),('write_own')) s(scope);
INSERT INTO customers(customer_name,salesperson_userid,salesperson_name)
VALUES ('Synthetic Alpha','dev-owner-a','Development Sales A'),
       ('Synthetic Beta','dev-owner-b','Development Sales B');
INSERT INTO lead_screening_results(screening_id,company_name,outreach_owner_userid,ai_lead_tier,contact_email)
VALUES ('LS-800001','Synthetic Alpha','dev-sales-a','A','alpha@example.test'),
       ('LS-800002','Synthetic Beta','dev-sales-b','B','beta@example.test');
