-- 032 回滚：删除 mail_prospect_advice。
-- 会丢失评分结果历史；默认拒绝执行，必须显式确认。
-- 用法：psql ... -v confirm_advice_rollback=YES -f rollback-032-mail-prospect-advice.sql
\if :{?confirm_advice_rollback}
\else
  \echo '未提供 -v confirm_advice_rollback=YES，已拒绝回滚；未删除任何对象。'
  \q
\endif

\echo '032 rollback: 即将删除 mail_prospect_advice；请先确认已有备份。'
SELECT COUNT(*) AS rows_to_delete FROM mail_prospect_advice;
DROP TABLE IF EXISTS mail_prospect_advice;
\echo '032 rollback: completed'
