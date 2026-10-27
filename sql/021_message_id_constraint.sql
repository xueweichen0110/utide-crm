-- 单独放行的约束变更：移除全局 Message-ID 唯一约束，改为按“归属 + 邮箱 + 文件夹 + UID”去重（cei_pilot_uid_key 已在 020 建立）。
-- 门槛：确认没有外部程序、定时脚本或集成依赖 customer_email_interactions_message_id_key 或 ON CONFLICT(message_id) 之后才执行。
-- 不确定时的后果：同一 Message-ID 出现在两个邮箱时写入会被拒绝（单邮箱首期不会触发）。不确定就先不应用，保持 020 状态。
DO $$
DECLARE
    constraint_oid OID;
BEGIN
    IF current_database() <> 'utide_crm' AND NOT (
        current_database() ~ '_(rehearsal|copy)$'
        AND COALESCE(current_setting('utide.mail_rehearsal', true), '') = 'on'
    ) THEN
        RAISE EXCEPTION '本迁移只允许 utide_crm，当前库为 %', current_database();
    END IF;
    constraint_oid := to_regclass('customer_email_interactions_message_id_key');
    IF constraint_oid IS NULL THEN
        RAISE EXCEPTION '未找到 customer_email_interactions_message_id_key，已停止：可能已应用过，或结构与本迁移预期不符';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'customer_email_interactions_message_id_key'
                      AND conrelid = to_regclass('customer_email_interactions')) THEN
        RAISE EXCEPTION 'customer_email_interactions_message_id_key 不是该表上的约束对象，须先人工核对';
    END IF;
    IF to_regclass('cei_pilot_uid_key') IS NULL THEN
        RAISE EXCEPTION '缺少 cei_pilot_uid_key，请先应用 020';
    END IF;
END $$;

ALTER TABLE customer_email_interactions
    DROP CONSTRAINT customer_email_interactions_message_id_key;
