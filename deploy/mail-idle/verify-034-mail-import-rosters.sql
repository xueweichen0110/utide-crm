-- 034 迁移后校验（只读）
\echo '034 verify: tables, columns, constraints'
DO $$
DECLARE missing TEXT;
BEGIN
    IF to_regclass('mail_import_batches') IS NULL THEN
        RAISE EXCEPTION 'mail_import_batches 未创建';
    END IF;
    IF to_regclass('mail_import_rows') IS NULL THEN
        RAISE EXCEPTION 'mail_import_rows 未创建';
    END IF;
    SELECT string_agg(name, ',') INTO missing
    FROM (VALUES ('batch_code'),('actor_userid'),('file_id'),('file_sha256'),('filename'),
                 ('file_bytes'),('sheet_count'),('row_count'),('mapping_hash'),('options_hash'),
                 ('plan_hash'),('plan'),('mapping_hints'),('summary'),('destinations'),
                 ('document_parse'),('state'),('result'),('confirmed_at')) AS required(name)
    WHERE NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema=current_schema() AND table_name='mail_import_batches'
          AND column_name=required.name);
    IF missing IS NOT NULL THEN
        RAISE EXCEPTION 'mail_import_batches 缺少字段：%', missing;
    END IF;
    SELECT string_agg(name, ',') INTO missing
    FROM (VALUES ('batch_code'),('sheet'),('row_number'),('kind'),('state'),('prospect_id'),
                 ('prospect_code'),('external_code'),('error'),('payload')) AS required(name)
    WHERE NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema=current_schema() AND table_name='mail_import_rows'
          AND column_name=required.name);
    IF missing IS NOT NULL THEN
        RAISE EXCEPTION 'mail_import_rows 缺少字段：%', missing;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema=current_schema() AND table_name='mail_prospects'
          AND column_name='extended_data' AND data_type='jsonb') THEN
        RAISE EXCEPTION 'mail_prospects.extended_data 未创建或类型不是 jsonb';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_indexes
        WHERE schemaname=current_schema() AND tablename='mail_import_rows'
          AND indexdef ILIKE '%UNIQUE%' AND indexdef ILIKE '%batch_code%'
          AND indexdef ILIKE '%sheet%' AND indexdef ILIKE '%row_number%') THEN
        RAISE EXCEPTION '缺少 (batch_code,sheet,row_number,kind) 唯一约束';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid='mail_prospect_previews'::regclass AND contype='c'
          AND pg_get_constraintdef(oid) LIKE '%import_roster%') THEN
        RAISE EXCEPTION '预览操作约束未包含 import_roster';
    END IF;
END $$;

SELECT state, COUNT(*) FROM mail_import_batches GROUP BY state ORDER BY state;
SELECT state, COUNT(*) FROM mail_import_rows GROUP BY state ORDER BY state;
SELECT COUNT(*) AS prospects_with_extended_data FROM mail_prospects WHERE extended_data <> '{}'::jsonb;
SELECT COUNT(*) AS duplicate_import_rows
FROM (SELECT batch_code,sheet,row_number,kind FROM mail_import_rows
      GROUP BY batch_code,sheet,row_number,kind HAVING COUNT(*)>1) AS d;
