-- Metadata report ONLY. This is not a migration; never creates or alters tables.
-- Run the complete script in DBeaver against utide_crm and export the report cell.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout = '15s';
SET LOCAL lock_timeout = '2s';

WITH requested(object_name) AS (
    VALUES ('agent_users'), ('user_resource_permissions'),
           ('access_request_nonces'), ('resource_access_audit'),
           ('customers'), ('contacts'), ('sales_activities'), ('opportunities'),
           ('products'), ('leads'), ('lead_contacts'), ('lead_conversions'),
           ('customer_candidates'), ('lead_screening_results'),
           ('customer_email_interactions'), ('outreach_email_events'),
           ('mail_pilot_sync'), ('mail_pilot_actions'), ('mail_pilot_messages'),
           ('schema_migrations'), ('alembic_version')
), objects AS (
    SELECT r.object_name, c.oid, c.relkind, c.relrowsecurity
    FROM requested r
    LEFT JOIN pg_catalog.pg_class c
      ON c.oid = pg_catalog.to_regclass(pg_catalog.format('public.%I', r.object_name))
)
SELECT pg_catalog.jsonb_pretty(pg_catalog.jsonb_build_object(
    'report_version', 1,
    'database', pg_catalog.current_database(),
    'expected_database', 'utide_crm',
    'is_expected_database', pg_catalog.current_database() = 'utide_crm',
    'server_version_num', pg_catalog.current_setting('server_version_num'),
    'transaction_read_only', pg_catalog.current_setting('transaction_read_only'),
    'public_objects', COALESCE((
        SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
            'name', c.relname, 'kind', c.relkind) ORDER BY c.relname)
        FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
    ), '[]'::jsonb),
    'objects', (
        SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
            'name', o.object_name,
            'exists', o.oid IS NOT NULL,
            'kind', o.relkind,
            'row_security_enabled', o.relrowsecurity,
            'columns', COALESCE((
                SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                    'position', a.attnum, 'name', a.attname,
                    'type', pg_catalog.format_type(a.atttypid, a.atttypmod),
                    'not_null', a.attnotnull, 'has_default', a.atthasdef,
                    'identity', a.attidentity, 'generated', a.attgenerated
                ) ORDER BY a.attnum)
                FROM pg_catalog.pg_attribute a
                WHERE a.attrelid = o.oid AND a.attnum > 0 AND NOT a.attisdropped
            ), '[]'::jsonb),
            'constraints', COALESCE((
                SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                    'name', k.conname, 'kind', k.contype, 'validated', k.convalidated,
                    'definition', pg_catalog.pg_get_constraintdef(k.oid, true)
                ) ORDER BY k.conname)
                FROM pg_catalog.pg_constraint k WHERE k.conrelid = o.oid
            ), '[]'::jsonb),
            'indexes', COALESCE((
                SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                    'name', ci.relname, 'unique', i.indisunique, 'valid', i.indisvalid,
                    'definition', pg_catalog.pg_get_indexdef(i.indexrelid)
                ) ORDER BY ci.relname)
                FROM pg_catalog.pg_index i
                JOIN pg_catalog.pg_class ci ON ci.oid = i.indexrelid
                WHERE i.indrelid = o.oid
            ), '[]'::jsonb),
            'triggers', COALESCE((
                SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                    'name', t.tgname, 'enabled', t.tgenabled,
                    'function_schema', pn.nspname, 'function_name', p.proname
                ) ORDER BY t.tgname)
                FROM pg_catalog.pg_trigger t
                JOIN pg_catalog.pg_proc p ON p.oid = t.tgfoid
                JOIN pg_catalog.pg_namespace pn ON pn.oid = p.pronamespace
                WHERE t.tgrelid = o.oid AND NOT t.tgisinternal
            ), '[]'::jsonb)
        ) ORDER BY o.object_name) FROM objects o
    ),
    'incoming_foreign_keys', COALESCE((
        SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
            'source_schema', ns.nspname, 'source_table', src.relname,
            'name', k.conname, 'definition', pg_catalog.pg_get_constraintdef(k.oid, true)
        ) ORDER BY ns.nspname, src.relname, k.conname)
        FROM pg_catalog.pg_constraint k
        JOIN pg_catalog.pg_class src ON src.oid = k.conrelid
        JOIN pg_catalog.pg_namespace ns ON ns.oid = src.relnamespace
        WHERE k.contype = 'f' AND k.confrelid IN (SELECT oid FROM objects WHERE oid IS NOT NULL)
    ), '[]'::jsonb)
)) AS report;

ROLLBACK;
