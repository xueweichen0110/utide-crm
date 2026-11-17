-- 034 回滚：默认归档保留导入批次与逐行结果，不删除追溯数据。
-- extended_data 列保留（删除会丢失字段去向与原始位置），代码回滚后不再读取即可。
-- 预览操作约束不回退：已有 import_roster 记录时回退约束会失败，保留宽松约束无副作用。
-- 用法：
--   归档（默认推荐）：psql ... -v confirm_import_archive=YES -f rollback-034-mail-import-rosters.sql
--   彻底删除（仅在确认无追溯价值时）：再加 -v confirm_import_drop=YES
-- 未提供 confirm_import_archive 时不做任何变更。
\if :{?confirm_import_archive}
\else
  \echo '未提供 -v confirm_import_archive=YES，未做任何变更；导入批次与逐行结果默认保留。'
  \echo '推荐先导出备份，再执行归档；不要默认删除 mail_import_batches / mail_import_rows。'
  \q
\endif

\if :{?confirm_import_drop}
\echo '警告：已显式要求删除导入追溯表，字段去向与批次记录将丢失。'
SELECT COUNT(*) AS batches_to_delete FROM mail_import_batches;
SELECT COUNT(*) AS rows_to_delete FROM mail_import_rows;
DROP TABLE IF EXISTS mail_import_rows;
DROP TABLE IF EXISTS mail_import_batches;
\echo '034 rollback: 已按显式要求删除导入追溯表；extended_data 列保留'
\else
DO $$
BEGIN
  IF to_regclass('mail_import_rows') IS NOT NULL THEN
    IF to_regclass('mail_import_rows_archived_20261117') IS NOT NULL THEN
      RAISE EXCEPTION '归档表 mail_import_rows_archived_20261117 已存在；请人工核对，本次未变更';
    END IF;
    ALTER TABLE mail_import_rows RENAME TO mail_import_rows_archived_20261117;
    RAISE NOTICE '034 rollback: mail_import_rows 已归档为 mail_import_rows_archived_20261117';
  END IF;
  IF to_regclass('mail_import_batches') IS NOT NULL THEN
    IF to_regclass('mail_import_batches_archived_20261117') IS NOT NULL THEN
      RAISE EXCEPTION '归档表 mail_import_batches_archived_20261117 已存在；请人工核对，本次未变更';
    END IF;
    ALTER TABLE mail_import_batches RENAME TO mail_import_batches_archived_20261117;
    RAISE NOTICE '034 rollback: mail_import_batches 已归档为 mail_import_batches_archived_20261117';
  END IF;
END $$;
\endif

\echo '034 rollback: completed（extended_data 与来源追溯数据保留）'
