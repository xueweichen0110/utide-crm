-- Administrator only. Confirm no external writer relies on ON CONFLICT(message_id).
-- Keeps all rows and the per-mailbox UID index. No CASCADE and no grants.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='30s';
DO $$
BEGIN
    IF current_database() NOT IN ('utide_crm','utide_test') THEN
        RAISE EXCEPTION 'Unexpected database: %',current_database();
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_index i
        WHERE i.indexrelid=to_regclass('public.cei_pilot_uid_key')
        AND i.indrelid='public.customer_email_interactions'::regclass
        AND i.indisunique AND i.indisvalid AND i.indisready
        AND i.indpred IS NULL AND i.indexprs IS NULL
        AND ARRAY(SELECT pg_get_indexdef(i.indexrelid,n,TRUE)
                  FROM generate_series(1,i.indnkeyatts) AS n)
            = ARRAY['actor_userid','mailbox','folder','uidvalidity','uid']::text[]
    ) THEN
        RAISE EXCEPTION 'Valid mailbox UID unique index required';
    END IF;
    IF to_regclass('public.customer_email_interactions_message_id_key') IS NOT NULL
       AND NOT EXISTS (
           SELECT 1 FROM pg_constraint WHERE conrelid='public.customer_email_interactions'::regclass
           AND conname='customer_email_interactions_message_id_key' AND contype='u'
           AND pg_get_constraintdef(oid)='UNIQUE (message_id)'
       ) THEN
        RAISE EXCEPTION 'Legacy object differs from expected constraint; review manually';
    END IF;
END $$;
ALTER TABLE public.customer_email_interactions
    DROP CONSTRAINT IF EXISTS customer_email_interactions_message_id_key;
COMMIT;
