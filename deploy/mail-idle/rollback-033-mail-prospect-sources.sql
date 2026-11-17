-- 033 回滚：默认归档保留 mail_prospect_sources，不删除来源追溯数据。
-- 代码回滚（停止使用多来源统计）不需要删除本表；保留归档可恢复来源标签与导入批次。
-- 用法：
--   归档（默认推荐）：psql ... -v confirm_source_archive=YES -f rollback-033-mail-prospect-sources.sql
--   彻底删除（仅在你确认无追溯价值时）：再加 -v confirm_source_drop=YES
-- 未提供 confirm_source_archive 时不做任何变更。
\if :{?confirm_source_archive}
\else
  \echo '未提供 -v confirm_source_archive=YES，未做任何变更；来源追溯数据默认保留。'
  \echo '推荐先导出备份，再执行归档；不要默认删除 mail_prospect_sources。'
  \q
\endif

\if :{?confirm_source_drop}
\echo '警告：已显式要求删除 mail_prospect_sources，来源标签与导入追溯将丢失。'
SELECT COUNT(*) AS rows_to_delete FROM mail_prospect_sources;
DROP TABLE IF EXISTS mail_prospect_sources;
\echo '033 rollback: 已按显式要求删除来源追溯表'
\else
DO $$
BEGIN
  IF to_regclass('mail_prospect_sources') IS NULL THEN
    RAISE NOTICE '033 rollback: mail_prospect_sources 不存在，无需归档';
    RETURN;
  END IF;
  IF to_regclass('mail_prospect_sources_archived_20261117') IS NOT NULL THEN
    RAISE EXCEPTION '归档表 mail_prospect_sources_archived_20261117 已存在；请人工核对，本次未变更';
  END IF;
  ALTER TABLE mail_prospect_sources RENAME TO mail_prospect_sources_archived_20261117;
  RAISE NOTICE '033 rollback: 已归档为 mail_prospect_sources_archived_20261117，数据保留';
END $$;
\endif

\echo '033 rollback: completed'
