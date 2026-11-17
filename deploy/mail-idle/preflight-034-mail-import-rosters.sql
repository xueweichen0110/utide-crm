-- 034 迁移前置检查（只读）
-- 依赖顺序：031 -> 032 -> 033 -> 034。034 不会自动执行前序迁移。
\echo '034 preflight: prerequisites and existing schema'
DO $$
BEGIN
    IF to_regclass('mail_prospects') IS NULL THEN
        RAISE EXCEPTION '缺少 mail_prospects：请先执行 sql/031_mail_prospects.sql';
    END IF;
    IF to_regclass('mail_prospect_previews') IS NULL THEN
        RAISE EXCEPTION '缺少 mail_prospect_previews：请先执行 sql/031_mail_prospects.sql';
    END IF;
    IF to_regclass('mail_prospect_sources') IS NULL THEN
        RAISE EXCEPTION '缺少 mail_prospect_sources：清单导入依赖来源追溯，请先执行 sql/033_mail_prospect_sources.sql';
    END IF;
    IF to_regclass('agent_users') IS NULL THEN
        RAISE EXCEPTION '缺少 agent_users：可信身份表未建立，不能保存导入操作者';
    END IF;
    IF to_regclass('mail_import_batches_archived_20261117') IS NOT NULL
       OR to_regclass('mail_import_rows_archived_20261117') IS NOT NULL THEN
        RAISE EXCEPTION '检测到已归档的 034 表；请先确认是否需要恢复或人工清理后再迁移';
    END IF;
END $$;

SELECT to_regclass('mail_prospects') AS mail_prospects,
       to_regclass('mail_prospect_sources') AS mail_prospect_sources,
       to_regclass('mail_prospect_previews') AS mail_prospect_previews,
       to_regclass('mail_import_batches') AS mail_import_batches,
       to_regclass('mail_import_rows') AS mail_import_rows;

SELECT column_name FROM information_schema.columns
WHERE table_schema=current_schema() AND table_name='mail_prospects'
  AND column_name='extended_data';

SELECT conname, pg_get_constraintdef(oid) AS definition
FROM pg_constraint
WHERE conrelid='mail_prospect_previews'::regclass AND contype='c';

SELECT COUNT(*) AS prospect_rows FROM mail_prospects;
