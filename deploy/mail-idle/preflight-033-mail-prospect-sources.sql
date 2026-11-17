-- 033 迁移前置检查（只读）
\echo '033 preflight: prerequisites'
DO $$
BEGIN
    IF to_regclass('mail_prospects') IS NULL THEN
        RAISE EXCEPTION '缺少 mail_prospects：请先执行 sql/031_mail_prospects.sql';
    END IF;
    IF to_regclass('agent_users') IS NULL THEN
        RAISE EXCEPTION '缺少 agent_users：可信身份表未建立，不能保存 imported_by';
    END IF;
END $$;

SELECT to_regclass('mail_prospects') AS mail_prospects,
       to_regclass('agent_users') AS agent_users,
       to_regclass('mail_prospect_sources') AS mail_prospect_sources;

SELECT COUNT(*) AS legacy_sources_to_backfill
FROM mail_prospects WHERE BTRIM(source_id) <> '';

SELECT column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_schema=current_schema() AND table_name='mail_prospect_sources'
ORDER BY ordinal_position;
