-- 目标库迁移状态检查（只读）
-- 用途：在“实际测试部署目标库”执行，判断 031→034 哪些已执行、哪些需要执行。
-- 约束：只读；不建表、不改列、不写数据。隔离验证库通过不代表目标库已经升级。
-- 用法：psql -U <role> -d <target_db> -v ON_ERROR_STOP=1 -f target-migration-state.sql

\echo '== 目标库身份 =='
SELECT current_database() AS database, current_user AS role, current_schema() AS schema;

\echo '== 迁移对象状态（present=true 表示已存在） =='
WITH objects(kind, name, present) AS (
    SELECT 'dependency', 'agent_users',
           to_regclass('agent_users') IS NOT NULL
    UNION ALL SELECT 'dependency', 'customer_email_interactions',
           to_regclass('customer_email_interactions') IS NOT NULL
    UNION ALL SELECT '031', 'sequence mail_prospect_seq',
           to_regclass('mail_prospect_seq') IS NOT NULL
    UNION ALL SELECT '031', 'table mail_prospects',
           to_regclass('mail_prospects') IS NOT NULL
    UNION ALL SELECT '031', 'table mail_prospect_contacts',
           to_regclass('mail_prospect_contacts') IS NOT NULL
    UNION ALL SELECT '031', 'table mail_prospect_previews',
           to_regclass('mail_prospect_previews') IS NOT NULL
    UNION ALL SELECT '031', 'table mail_prospect_events',
           to_regclass('mail_prospect_events') IS NOT NULL
    UNION ALL SELECT '031', 'table mail_prospect_links',
           to_regclass('mail_prospect_links') IS NOT NULL
    UNION ALL SELECT '031', 'table mail_followups (PK rebuild target)',
           to_regclass('mail_followups') IS NOT NULL
    UNION ALL SELECT '032', 'table mail_prospect_advice',
           to_regclass('mail_prospect_advice') IS NOT NULL
    UNION ALL SELECT '033', 'table mail_prospect_sources',
           to_regclass('mail_prospect_sources') IS NOT NULL
    UNION ALL SELECT '034', 'table mail_import_batches',
           to_regclass('mail_import_batches') IS NOT NULL
    UNION ALL SELECT '034', 'table mail_import_rows',
           to_regclass('mail_import_rows') IS NOT NULL
    UNION ALL SELECT '034', 'column mail_prospects.extended_data',
           EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_schema = current_schema()
                     AND table_name = 'mail_prospects'
                     AND column_name = 'extended_data')
    UNION ALL SELECT '034', 'constraint previews.import_roster',
           EXISTS (SELECT 1 FROM pg_constraint
                   WHERE conrelid = to_regclass('mail_prospect_previews')
                     AND pg_get_constraintdef(oid) LIKE '%import_roster%')
    UNION ALL SELECT '034', 'archive batches_archived_20261117',
           to_regclass('mail_import_batches_archived_20261117') IS NOT NULL
    UNION ALL SELECT '034', 'archive rows_archived_20261117',
           to_regclass('mail_import_rows_archived_20261117') IS NOT NULL
)
SELECT kind, name, present FROM objects ORDER BY kind, name;

\echo '== 结论 =='
WITH objects AS (
    SELECT '031' AS kind, to_regclass('mail_prospects') IS NOT NULL
           AND to_regclass('mail_prospect_previews') IS NOT NULL
           AND to_regclass('mail_prospect_links') IS NOT NULL AS present
    UNION ALL SELECT '032', to_regclass('mail_prospect_advice') IS NOT NULL
    UNION ALL SELECT '033', to_regclass('mail_prospect_sources') IS NOT NULL
    UNION ALL SELECT '034', to_regclass('mail_import_batches') IS NOT NULL
           AND to_regclass('mail_import_rows') IS NOT NULL
),
summary AS (
    SELECT bool_and(present) AS all_present, bool_or(present) AS any_present FROM objects
)
SELECT CASE
         WHEN all_present THEN 'all_present：只核验结构，不要重跑迁移'
         WHEN NOT any_present THEN 'none_present：按 031→032→033→034 顺序执行'
         ELSE 'partial：停止，逐项核对缺哪一步后再决定，不要整段重跑'
       END AS migration_verdict
FROM summary;

\echo '== 现有数据量（仅参考，不修改） =='
-- 仅为已存在的表生成查询，避免迁移尚未执行时引用缺失关系。
SELECT format('SELECT %L AS object, count(*) AS rows FROM %s;', name, to_regclass(name))
FROM (VALUES ('mail_prospects'), ('mail_prospect_sources'),
             ('mail_import_batches'), ('mail_import_rows')) AS tables(name)
WHERE to_regclass(name) IS NOT NULL
\gexec
