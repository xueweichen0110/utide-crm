-- TEST upgrade after reviewed 015/016; use scripts.migrate_sales_leads.
-- No production initialization, grants or reassignment of legacy mail.
DO $$ BEGIN
    IF current_database() !~ '_(test|dev)$' THEN
        RAISE EXCEPTION 'Sales-lead test upgrade requires *_test/*_dev database';
    END IF;
END $$;
CREATE TABLE leads (
    id BIGSERIAL PRIMARY KEY, company_name TEXT NOT NULL, name_key TEXT NOT NULL,
    website TEXT NOT NULL DEFAULT '', website_host TEXT NOT NULL DEFAULT '', source TEXT NOT NULL,
    salesperson_userid TEXT NOT NULL, created_by TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','converted','closed')),
    do_not_contact BOOLEAN NOT NULL DEFAULT FALSE,
    screening_id BIGINT UNIQUE REFERENCES lead_screening_results(id),
    candidate_id BIGINT UNIQUE REFERENCES customer_candidates(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX leads_owner ON leads(salesperson_userid,id);
CREATE INDEX leads_name ON leads(name_key);
CREATE INDEX leads_host ON leads(website_host) WHERE website_host<>'';
CREATE TABLE lead_contacts (
    id BIGSERIAL PRIMARY KEY, lead_id BIGINT NOT NULL REFERENCES leads(id),
    contact_name VARCHAR(255) NOT NULL DEFAULT '', email VARCHAR(255) NOT NULL, source TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), UNIQUE(lead_id,email),
    CHECK(email=LOWER(BTRIM(email)))
);
CREATE INDEX lead_contacts_email ON lead_contacts(email);
CREATE TABLE lead_conversions (
    lead_id BIGINT PRIMARY KEY REFERENCES leads(id),
    actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    token_hash TEXT NOT NULL UNIQUE, snapshot_hash TEXT NOT NULL, reason TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','applied')),
    customer_id BIGINT REFERENCES customers(id), contact_map JSONB NOT NULL DEFAULT '{}',
    confirmed_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK((state='applied')=(customer_id IS NOT NULL))
);
ALTER TABLE customer_email_interactions ADD COLUMN business_lead_id BIGINT REFERENCES leads(id);
CREATE INDEX cei_business_lead ON customer_email_interactions(business_lead_id) WHERE business_lead_id IS NOT NULL;
ALTER TABLE outreach_email_events
    ALTER COLUMN lead_id DROP NOT NULL,
    ADD COLUMN business_lead_id BIGINT REFERENCES leads(id),
    ADD CONSTRAINT outreach_event_one_lead CHECK(num_nonnulls(lead_id,business_lead_id)=1);
CREATE UNIQUE INDEX outreach_business_event ON outreach_email_events(mailbox,message_id,business_lead_id)
    WHERE business_lead_id IS NOT NULL;
-- Append only: retain existing view column order and meanings.
CREATE OR REPLACE VIEW mail_pilot_messages AS
SELECT id,actor_userid,mailbox,folder,uidvalidity,uid,message_id,logical_key,
    CASE direction WHEN 'inbound' THEN 'received' WHEN 'outbound' THEN 'sent' END AS direction,
    COALESCE(sender_email,'') AS sender,COALESCE(recipient_emails,'{}'::text[]) AS recipients,
    COALESCE(subject,'') AS subject,COALESCE(body_text,'') AS body,refs,
    COALESCE(CASE direction WHEN 'outbound' THEN sent_at ELSE received_at END,created_at) AS occurred_at,
    event_kind,ingest_mode,lead_id,customer_id,match_status,created_at,business_lead_id
FROM customer_email_interactions WHERE actor_userid IS NOT NULL;
