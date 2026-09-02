CREATE TABLE IF NOT EXISTS customer_candidates (
    id BIGSERIAL PRIMARY KEY,
    source VARCHAR(50) NOT NULL,
    source_external_id VARCHAR(100) NOT NULL,
    customer_name TEXT NOT NULL,
    street_address TEXT,
    city VARCHAR(100),
    state VARCHAR(50),
    zip_code VARCHAR(20),
    country VARCHAR(50),
    phone VARCHAR(100),
    website TEXT,
    latitude NUMERIC,
    longitude NUMERIC,
    distance VARCHAR(50),
    source_query TEXT,
    source_url TEXT,
    collected_at TIMESTAMPTZ,
    qualification_status VARCHAR(50) DEFAULT 'pending',
    qualification_score NUMERIC,
    qualification_reason TEXT,
    crm_customer_id BIGINT REFERENCES customers(id),
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT customer_candidates_source_external_id_key
        UNIQUE (source, source_external_id)
);

CREATE INDEX IF NOT EXISTS customer_candidates_crm_customer_id_idx
    ON customer_candidates (crm_customer_id);
