-- Disposable fixture matching the user-supplied production DDL. NOT a production migration.
CREATE TABLE customer_email_interactions (
    id BIGSERIAL NOT NULL PRIMARY KEY,
    message_id TEXT NOT NULL,
    thread_id TEXT,
    mailbox TEXT NOT NULL,
    direction TEXT NOT NULL,
    sender_email TEXT,
    recipient_emails TEXT[],
    subject TEXT,
    body_text TEXT,
    received_at TIMESTAMPTZ,
    sent_at TIMESTAMPTZ,
    customer_id BIGINT,
    contact_id BIGINT,
    salesperson_id BIGINT,
    ai_intent TEXT,
    ai_intent_score NUMERIC,
    ai_priority TEXT,
    ai_products TEXT[],
    ai_quantities TEXT[],
    ai_requested_coa BOOLEAN,
    ai_requested_price BOOLEAN,
    ai_requested_sample BOOLEAN,
    ai_requested_moq BOOLEAN,
    ai_summary TEXT,
    ai_next_action TEXT,
    response_status TEXT DEFAULT 'pending',
    handled_by TEXT,
    handled_at TIMESTAMPTZ,
    crm_activity_id BIGINT,
    raw_data JSONB,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT customer_email_interactions_direction_check CHECK(direction IN ('inbound','outbound')),
    CONSTRAINT customer_email_interactions_message_id_key UNIQUE(message_id)
);
CREATE INDEX idx_email_interactions_contact_id ON customer_email_interactions(contact_id);
CREATE INDEX idx_email_interactions_customer_id ON customer_email_interactions(customer_id);
CREATE INDEX idx_email_interactions_priority ON customer_email_interactions(ai_priority);
CREATE INDEX idx_email_interactions_received_at ON customer_email_interactions(received_at DESC);
CREATE INDEX idx_email_interactions_status ON customer_email_interactions(response_status);
