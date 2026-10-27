-- Explicit maintenance-window migration. Never run automatically on startup.
LOCK TABLE public.lead_signals, public.intelligence_runs IN ACCESS EXCLUSIVE MODE;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.lead_signals WHERE
        source_record_id IS NULL OR btrim(source_record_id) = '' OR
        product_name IS NULL OR btrim(product_name) = '' OR
        company_name IS NULL OR btrim(company_name) = '' OR
        signal_source IS NULL OR btrim(signal_source) = '') THEN
        RAISE EXCEPTION 'Legacy signals contain missing event keys; reconcile first, no data deleted';
    END IF;
    IF EXISTS (SELECT 1 FROM public.lead_signals GROUP BY product_name, company_name,
        signal_source, source_record_id HAVING count(*) > 1) THEN
        RAISE EXCEPTION 'Legacy signals contain duplicate event keys; reconcile first';
    END IF;
END $$;

ALTER TABLE public.lead_signals
    ADD COLUMN IF NOT EXISTS market_intelligence_code varchar(32),
    ADD COLUMN IF NOT EXISTS sync_create_attempted_at timestamptz,
    ADD COLUMN IF NOT EXISTS sync_last_attempt_at timestamptz;
ALTER TABLE public.intelligence_runs
    ADD COLUMN IF NOT EXISTS run_code varchar(64),
    ADD COLUMN IF NOT EXISTS sync_create_attempted_at timestamptz,
    ADD COLUMN IF NOT EXISTS sync_last_attempt_at timestamptz;

-- Preserve previously assigned business codes, rather than changing CRM identity.
UPDATE public.lead_signals SET market_intelligence_code =
    'MI-' || CASE WHEN length(id::text) < 6 THEN lpad(id::text, 6, '0') ELSE id::text END
WHERE market_intelligence_code IS NULL;
UPDATE public.intelligence_runs SET run_code = 'IR-' || id::text WHERE run_code IS NULL;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.lead_signals WHERE btrim(market_intelligence_code) = '') OR
       EXISTS (SELECT 1 FROM public.intelligence_runs WHERE btrim(run_code) = '') THEN
        RAISE EXCEPTION 'Blank legacy business codes; reconcile before migration';
    END IF;
END $$;

CREATE OR REPLACE FUNCTION public.set_market_intelligence_code()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.market_intelligence_code IS DISTINCT FROM NEW.market_intelligence_code THEN
        RAISE EXCEPTION 'Market intelligence business code is immutable';
    END IF;
    IF NEW.market_intelligence_code IS NULL THEN
        NEW.market_intelligence_code := 'MI-' || CASE WHEN length(NEW.id::text) < 6
            THEN lpad(NEW.id::text, 6, '0') ELSE NEW.id::text END;
    END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS lead_signals_set_market_intelligence_code ON public.lead_signals;
CREATE TRIGGER lead_signals_set_market_intelligence_code
BEFORE INSERT OR UPDATE OF id, market_intelligence_code ON public.lead_signals
FOR EACH ROW EXECUTE FUNCTION public.set_market_intelligence_code();

CREATE OR REPLACE FUNCTION public.set_intelligence_run_code()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.run_code IS DISTINCT FROM NEW.run_code THEN
        RAISE EXCEPTION 'Intelligence run business code is immutable';
    END IF;
    IF NEW.run_code IS NULL THEN NEW.run_code := 'IR-' || NEW.id::text; END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS intelligence_runs_set_code ON public.intelligence_runs;
CREATE TRIGGER intelligence_runs_set_code
BEFORE INSERT OR UPDATE OF id, run_code ON public.intelligence_runs
FOR EACH ROW EXECUTE FUNCTION public.set_intelligence_run_code();

ALTER TABLE public.lead_signals
    ALTER COLUMN market_intelligence_code SET NOT NULL,
    ALTER COLUMN source_record_id SET NOT NULL;
ALTER TABLE public.intelligence_runs ALTER COLUMN run_code SET NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS lead_signals_event_uidx
    ON public.lead_signals(product_name, company_name, signal_source, source_record_id);
CREATE UNIQUE INDEX IF NOT EXISTS lead_signals_market_intelligence_code_uidx
    ON public.lead_signals(market_intelligence_code);
CREATE UNIQUE INDEX IF NOT EXISTS intelligence_runs_code_uidx
    ON public.intelligence_runs(run_code);

-- Re-send linked rows to populate newly configured CRM code fields safely via update.
UPDATE public.lead_signals SET sync_status = 'pending' WHERE wecom_record_id IS NOT NULL;
UPDATE public.intelligence_runs SET sync_status = 'pending'
WHERE wecom_record_id IS NOT NULL AND run_status IN ('success', 'failed');

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.lead_signals'::regclass
        AND conname = 'intelligence_event_keys_nonblank') THEN
        ALTER TABLE public.lead_signals ADD CONSTRAINT intelligence_event_keys_nonblank CHECK (
            btrim(product_name) <> '' AND btrim(company_name) <> '' AND
            btrim(signal_source) <> '' AND btrim(source_record_id) <> '');
    END IF;
END $$;
