-- 031 回滚：仅测试环境，先停止 api / scheduler，再执行。
-- 会删除本轮新增的待触达表；不会删除 customer_email_interactions 或历史邮件。
BEGIN;

-- 若同一邮箱+收件人已产生多个销售的不同跟进记录，旧主键无法表达，必须人工处理后再回滚。
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM mail_followups
        GROUP BY actor_userid, mailbox, recipient_email HAVING count(*) > 1
    ) THEN
        RAISE EXCEPTION '存在同一邮箱+收件人的多销售跟进记录；回滚会丢失区分，请先人工合并或导出';
    END IF;
END $$;

DROP TABLE IF EXISTS mail_prospect_links;
DROP TABLE IF EXISTS mail_prospect_events;
DROP TABLE IF EXISTS mail_prospect_previews;
DROP TABLE IF EXISTS mail_prospect_contacts;
DROP TABLE IF EXISTS mail_prospects;
DROP SEQUENCE IF EXISTS mail_prospect_seq;

ALTER TABLE mail_followups DROP CONSTRAINT IF EXISTS mail_followups_pkey;
ALTER TABLE mail_followups ADD CONSTRAINT mail_followups_pkey PRIMARY KEY (mailbox, recipient_email);

COMMIT;
