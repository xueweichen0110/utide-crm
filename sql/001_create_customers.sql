CREATE TABLE customers (
    id BIGSERIAL PRIMARY KEY,

    customer_code VARCHAR(50) UNIQUE NOT NULL,
    customer_name VARCHAR(255) NOT NULL,

    customer_type VARCHAR(100),
    country_region VARCHAR(100),
    source VARCHAR(100),

    sales_owner_id VARCHAR(100),
    sales_manager_id VARCHAR(100),
    sales_team VARCHAR(100),

    status VARCHAR(50),

    expected_purchase_qty_g NUMERIC(14,3),

    customer_rating VARCHAR(10),
    suggested_rating VARCHAR(10),

    rating_adjustment_reason TEXT,
    rating_basis TEXT,

    manager_confirmation_required BOOLEAN DEFAULT FALSE,
    manager_confirmation_status VARCHAR(50),

    purchase_frequency VARCHAR(100),

    first_order_date DATE,
    next_followup_date DATE,

    notes TEXT,

    wecom_record_id VARCHAR(100),
    sync_status VARCHAR(20) DEFAULT 'pending',
    last_synced_at TIMESTAMPTZ,
    sync_error TEXT,

    created_by VARCHAR(100),
    updated_by VARCHAR(100),

    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
SELECT current_database(), current_schema();


SELECT table_schema, table_name
FROM information_schema.tables
WHERE table_name = 'customers';

SELECT * FROM customers;

SELECT
    customer_code,
    customer_name,
    wecom_record_id,
    sync_status
FROM customers;

ALTER TABLE customers
ADD COLUMN state VARCHAR(255);

select * from customers c 
limit 5;

SELECT
    id,
    customer_code,
    customer_name,
    wecom_record_id,
    sync_status
FROM customers;

UPDATE customers
SET
    sync_status = 'pending',
    sync_error = NULL
WHERE customer_code = 'CUST-TEST-001';

UPDATE customers
SET
    customer_name = 'Test Pharma Updated',
    sync_status = 'pending'
WHERE customer_code = 'CUST-TEST-001';

UPDATE customers
SET
    customer_name = 'Test Pharma V2',
    sync_status = 'pending'
WHERE customer_code = 'CUST-TEST-001';

