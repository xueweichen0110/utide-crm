-- 031 迁移后校验：只读。逐项与预期比对后再开同步开关。
\echo '== 1. 五张新表 + 序列 =='
SELECT c.relname, c.relkind
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relname IN ('mail_prospects','mail_prospect_contacts','mail_prospect_previews',
                    'mail_prospect_events','mail_prospect_links','mail_prospect_seq')
ORDER BY 1;

\echo '== 2. 每张表列数（预期 prospects 19 / contacts 10 / previews 10 / events 6 / links 8） =='
SELECT table_name, count(*) AS columns
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name IN ('mail_prospects','mail_prospect_contacts','mail_prospect_previews',
                     'mail_prospect_events','mail_prospect_links')
GROUP BY table_name ORDER BY table_name;

\echo '== 3. mail_followups 主键（预期 (actor_userid, mailbox, recipient_email)） =='
SELECT conname, pg_get_constraintdef(oid)
FROM pg_constraint
WHERE conrelid = 'mail_followups'::regclass AND contype = 'p';

\echo '== 4. 外键与唯一约束 =='
SELECT conrelid::regclass AS table_name, conname, pg_get_constraintdef(oid)
FROM pg_constraint
WHERE conrelid IN ('mail_prospects'::regclass, 'mail_prospect_contacts'::regclass,
                   'mail_prospect_links'::regclass)
ORDER BY 1, 2;

\echo '== 5. 行为空 =='
SELECT (SELECT count(*) FROM mail_prospects) AS prospects,
       (SELECT count(*) FROM mail_prospect_contacts) AS contacts,
       (SELECT count(*) FROM mail_prospect_links) AS links;

\echo '== 6. 序列可读 =='
SELECT last_value, is_called FROM mail_prospect_seq;
