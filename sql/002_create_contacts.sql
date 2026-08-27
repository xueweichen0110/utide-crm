CREATE TABLE contacts (
    id BIGSERIAL PRIMARY KEY,
    contact_code VARCHAR(50) UNIQUE NOT NULL,

    -- PostgreSQL 内部外键
    customer_id BIGINT NOT NULL
        REFERENCES customers(id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,

    contact_name VARCHAR(255) NOT NULL,
    position VARCHAR(255),
    department VARCHAR(255),

    email VARCHAR(255),
    phone VARCHAR(100),

    notes TEXT,

    -- 企业微信中该联系人记录自己的 record_id
    wecom_record_id VARCHAR(100),

    sync_status VARCHAR(20) DEFAULT 'pending'
        CHECK (sync_status IN ('pending', 'synced', 'failed')),

    last_synced_at TIMESTAMPTZ,
    sync_error TEXT,

    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);



SELECT
    id,
    customer_code,
    customer_name,
    wecom_record_id
FROM customers
WHERE customer_code = 'CUST-TEST-001';

INSERT INTO contacts (
    contact_code,
    customer_id,
    contact_name,
    position,
    email,
    phone
)
VALUES (
    'CONT-TEST-001',
    1,
    'John Smith',
    'Purchasing Manager',
    'john.smith@example.com',
    '+1-555-123-4567'
);

SELECT * FROM contacts;

SELECT
    c.contact_code,
    c.contact_name,
    c.customer_id,
    cu.customer_name,
    cu.wecom_record_id AS customer_wecom_record_id,
    c.wecom_record_id AS contact_wecom_record_id,
    c.sync_status

FROM contacts c

JOIN customers cu
    ON c.customer_id = cu.id;

UPDATE contacts
SET
    sync_status = 'pending',
    sync_error = NULL
WHERE contact_code = 'CONT-TEST-001';


CREATE INDEX idx_contacts_customer_id
ON contacts(customer_id);

--创建索引--
CREATE INDEX idx_customers_wecom_record_id
ON customers(wecom_record_id);

CREATE INDEX idx_contacts_sync_status
ON contacts(sync_status);
