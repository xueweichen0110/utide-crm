BEGIN;

-- The database id remains the internal primary key. This code is the stable,
-- cross-system business identifier exposed to both WeCom tables.
ALTER TABLE lead_signals
    ADD COLUMN IF NOT EXISTS market_intelligence_code VARCHAR(32);

UPDATE lead_signals
SET market_intelligence_code = 'MI-' || LPAD(id::text, 6, '0')
WHERE market_intelligence_code IS NULL
   OR market_intelligence_code <> 'MI-' || LPAD(id::text, 6, '0');

CREATE OR REPLACE FUNCTION set_market_intelligence_code()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.market_intelligence_code := 'MI-' || LPAD(NEW.id::text, 6, '0');
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS lead_signals_set_market_intelligence_code
    ON lead_signals;
CREATE TRIGGER lead_signals_set_market_intelligence_code
BEFORE INSERT OR UPDATE OF id, market_intelligence_code ON lead_signals
FOR EACH ROW
EXECUTE FUNCTION set_market_intelligence_code();

ALTER TABLE lead_signals
    ALTER COLUMN market_intelligence_code SET NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS
    lead_signals_market_intelligence_code_uidx
    ON lead_signals (market_intelligence_code);

ALTER TABLE lead_screening_results
    ADD COLUMN IF NOT EXISTS market_intelligence_code VARCHAR(32);

UPDATE lead_screening_results AS result
SET market_intelligence_code = signal.market_intelligence_code
FROM lead_signals AS signal
WHERE result.lead_signal_id = signal.id
  AND result.market_intelligence_code IS DISTINCT FROM
      signal.market_intelligence_code;

-- Legacy screening rows can be orphaned (missing/null lead_signal_id). They
-- cannot be assigned a truthful cross-system code, so leave those rows NULL.
-- The screening runner always supplies this field for new linked results.

CREATE INDEX IF NOT EXISTS
    lead_screening_results_market_intelligence_code_idx
    ON lead_screening_results (market_intelligence_code);

-- Force existing rows through the normal sync path so both WeCom tables are
-- backfilled with the new business identifier.
UPDATE lead_signals
SET sync_status = 'pending', updated_at = CURRENT_TIMESTAMP;

UPDATE lead_screening_results
SET sync_status = 'pending', updated_at = CURRENT_TIMESTAMP;

COMMIT;
