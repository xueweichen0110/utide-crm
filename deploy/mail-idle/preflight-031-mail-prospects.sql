-- 031 迁移前检查：只读，不改数据。任何一项异常先停止。
\echo '== 1. 基础表存在（应返回 agent_users / mail_followups） =='
SELECT to_regclass('public.agent_users') AS agent_users,
       to_regclass('public.mail_followups') AS mail_followups;

\echo '== 2. 本次新增对象（全新环境应为空） =='
SELECT c.relname, c.relkind
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relname IN ('mail_prospects','mail_prospect_contacts','mail_prospect_previews',
                    'mail_prospect_events','mail_prospect_links','mail_prospect_seq')
ORDER BY 1;

\echo '== 3. mail_followups 当前主键 =='
SELECT conname, pg_get_constraintdef(oid)
FROM pg_constraint
WHERE conrelid = 'mail_followups'::regclass AND contype = 'p';

\echo '== 4. 跟进表规模与重复键（重复键必须为空） =='
SELECT count(*) AS followup_rows FROM mail_followups;
SELECT actor_userid, mailbox, recipient_email, count(*)
FROM mail_followups
GROUP BY 1, 2, 3 HAVING count(*) > 1;
