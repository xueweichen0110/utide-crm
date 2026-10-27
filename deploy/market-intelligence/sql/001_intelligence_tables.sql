-- Baseline schema for exactly the two market-intelligence tables.
-- Existing tables are preserved; preflight detects missing legacy columns.
CREATE TABLE IF NOT EXISTS public.lead_signals (
    id bigserial PRIMARY KEY,
    product_name varchar(255) NOT NULL,
    company_name varchar(500) NOT NULL,
    signal_type varchar(100) NOT NULL,
    signal_source varchar(100) NOT NULL,
    source_record_id varchar(255),
    source_url text,
    evidence text,
    ai_summary text,
    signal_date date,
    confidence numeric(5,4),
    lead_score numeric(5,2),
    country_region varchar(100),
    review_status varchar(50) DEFAULT 'pending',
    created_at timestamptz DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz DEFAULT CURRENT_TIMESTAMP,
    sponsor_class varchar(100),
    study_status varchar(100),
    product_is_intervention boolean,
    trial_has_us_location boolean,
    intervention_names jsonb,
    priority_level varchar(50),
    wecom_record_id varchar(255),
    sync_status varchar(50) DEFAULT 'pending',
    last_synced_at timestamptz,
    sync_error text,
    signal_category varchar(50),
    jurisdiction varchar(50),
    raw_data jsonb,
    CONSTRAINT lead_signals_product_name_company_name_signal_source_source_key
        UNIQUE(product_name, company_name, signal_source, source_record_id)
);

CREATE TABLE IF NOT EXISTS public.intelligence_runs (
    id bigserial PRIMARY KEY,
    product_name varchar(255) NOT NULL,
    source_name varchar(100) NOT NULL,
    run_started_at timestamptz,
    run_finished_at timestamptz,
    records_found integer,
    records_inserted integer,
    records_updated integer,
    records_unchanged integer,
    run_status varchar(50),
    error_message text,
    wecom_record_id varchar(255),
    sync_status varchar(50) DEFAULT 'pending',
    last_synced_at timestamptz,
    sync_error text
);
CREATE INDEX IF NOT EXISTS idx_lead_signals_product_name ON public.lead_signals(product_name);
CREATE INDEX IF NOT EXISTS idx_intelligence_runs_product_name ON public.intelligence_runs(product_name);
