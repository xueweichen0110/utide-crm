-- 033 迁移后校验（只读）
\echo '033 verify: table, unique key, backfill'
DO $$
DECLARE missing TEXT;
BEGIN
    IF to_regclass('mail_prospect_sources') IS NULL THEN
        RAISE EXCEPTION 'mail_prospect_sources 未创建';
    END IF;
    SELECT string_agg(name, ',') INTO missing
    FROM (VALUES ('prospect_id'),('source_id'),('source_name'),('source_ref'),
                 ('import_batch_id'),('imported_at'),('imported_by'),('evidence')) AS required(name)
    WHERE NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema=current_schema() AND table_name='mail_prospect_sources'
          AND column_name=required.name);
    IF missing IS NOT NULL THEN
        RAISE EXCEPTION 'mail_prospect_sources 缺少字段：%', missing;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_indexes
        WHERE schemaname=current_schema() AND tablename='mail_prospect_sources'
          AND indexdef ILIKE '%UNIQUE%' AND indexdef ILIKE '%prospect_id%'
          AND indexdef ILIKE '%source_id%') THEN
        RAISE EXCEPTION '缺少 (prospect_id,source_id,source_ref,import_batch_id) 唯一约束';
    END IF;
END $$;

SELECT COUNT(*) AS source_rows FROM mail_prospect_sources;
SELECT COUNT(*) AS companies_with_multiple_sources
FROM (SELECT prospect_id FROM mail_prospect_sources GROUP BY prospect_id HAVING COUNT(DISTINCT source_id)>1) AS d;
SELECT COUNT(*) AS duplicate_import_rows
FROM (SELECT prospect_id,source_id,source_ref,import_batch_id
      FROM mail_prospect_sources
      GROUP BY prospect_id,source_id,source_ref,import_batch_id HAVING COUNT(*)>1) AS d;
