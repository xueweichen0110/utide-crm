BEGIN;
ALTER TABLE fda_503b_facilities ADD COLUMN IF NOT EXISTS ai_lead_record_id TEXT;
ALTER TABLE fda_503b_facilities ADD COLUMN IF NOT EXISTS entered_ai_screening BOOLEAN NOT NULL DEFAULT FALSE;
CREATE TABLE IF NOT EXISTS fda_503b_lead_links (
    facility_id BIGINT PRIMARY KEY REFERENCES fda_503b_facilities(id),
    normalized_name TEXT NOT NULL,
    lead_record_id TEXT,
    status TEXT NOT NULL CHECK(status IN ('create_started', 'link_pending', 'linked')),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMIT;
