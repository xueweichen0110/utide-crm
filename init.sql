CREATE TABLE IF NOT EXISTS customers (
    id BIGSERIAL PRIMARY KEY,

    customer_id VARCHAR(50) UNIQUE NOT NULL,
    company_name VARCHAR(255) NOT NULL,

    country VARCHAR(100),
    website VARCHAR(255),

    owner_name VARCHAR(100),

    rating VARCHAR(10)
        CHECK (rating IN ('S', 'A', 'B', 'C') OR rating IS NULL),

    status VARCHAR(50) DEFAULT 'Active',

    source VARCHAR(50),

    wecom_record_id VARCHAR(100),

    sync_status VARCHAR(20) DEFAULT 'pending'
        CHECK (sync_status IN ('pending', 'synced', 'failed')),

    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
