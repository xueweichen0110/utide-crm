-- 032 迁移前置检查（只读；不修改任何对象）
-- 目的：确认 031 的待触达表与可信用户表已存在，避免在不完整基线上执行。
\echo '032 preflight: prerequisites'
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
       to_regclass('mail_prospect_advice') AS mail_prospect_advice;

-- 已存在时检查结构是否与 032 一致；不一致先人工核对，不要直接重复执行。
SELECT column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_schema=current_schema() AND table_name='mail_prospect_advice'
ORDER BY ordinal_position;
