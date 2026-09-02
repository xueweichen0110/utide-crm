BEGIN;

CREATE TABLE IF NOT EXISTS wecom_customer_snapshot (
    customer_code TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    normalized_customer_name TEXT NOT NULL,
    duplicate_flag TEXT,
    customer_type TEXT,
    country_region TEXT,
    source TEXT,
    sales_owner TEXT,
    status TEXT,
    customer_rating TEXT,
    snapshot_date DATE NOT NULL,
    raw_data JSONB NOT NULL,
    imported_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS wecom_customer_snapshot_name_idx
    ON wecom_customer_snapshot (normalized_customer_name);

COMMIT;
