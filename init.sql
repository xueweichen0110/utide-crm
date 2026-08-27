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

-- ============================================================
-- 注意：上面 customers 的 DDL 为旧版（company_name/country/website），
-- 与当前数据库里实际 customers 表结构不一致，不要直接用它重建库。
-- 下面两张表是 api.py 实时写入所必需的，原 init.sql 漏建，已在此补齐。
-- ============================================================

CREATE TABLE IF NOT EXISTS sales_activities (
    id BIGSERIAL PRIMARY KEY,
    customer_id BIGINT NOT NULL,
    contact_id BIGINT,
    opportunity_id BIGINT,
    activity_type VARCHAR(50),
    channel VARCHAR(50),
    raw_text TEXT,
    ai_summary TEXT,
    product_name VARCHAR(255),
    demand_quantity_g NUMERIC,
    customer_request TEXT,
    main_obstacle TEXT,
    next_action TEXT,
    next_followup_date DATE,
    salesperson VARCHAR(100),
    is_effective BOOLEAN,
    salesperson_userid VARCHAR(100),
    salesperson_name VARCHAR(100),
    db_activity_code VARCHAR(50),
    wecom_record_id VARCHAR(100),
    sync_status VARCHAR(20) DEFAULT 'pending'
        CHECK (sync_status IN ('pending', 'synced', 'failed')),
    last_synced_at TIMESTAMPTZ,
    sync_error TEXT,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS opportunities (
    id BIGSERIAL PRIMARY KEY,
    customer_id BIGINT NOT NULL,
    contact_id BIGINT,
    product_name VARCHAR(255),
    stage VARCHAR(50),
    expected_quantity_g NUMERIC,
    purchase_frequency VARCHAR(50),
    decision_maker VARCHAR(100),
    customer_need TEXT,
    core_concern TEXT,
    next_action TEXT,
    expected_close_cycle VARCHAR(50),
    status VARCHAR(50) DEFAULT 'open',
    db_opportunity_code VARCHAR(50),
    salesperson_userid VARCHAR(100),
    salesperson_name VARCHAR(100),
    wecom_record_id VARCHAR(100),
    sync_status VARCHAR(20) DEFAULT 'pending'
        CHECK (sync_status IN ('pending', 'synced', 'failed')),
    last_synced_at TIMESTAMPTZ,
    sync_error TEXT,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
