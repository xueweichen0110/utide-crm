-- AI线索录入所需的最小数据库权限。管理员执行；不新建任何表，不授予 write_all/admin。
-- 应用级 ai_crm/write_own 仍需逐人授权，本文件只给应用角色 utide_mail_app 精确列权限。
BEGIN;

-- 线索主表：单联系写入现有列，只放开录入所需列。
GRANT SELECT ON lead_screening_results TO utide_mail_app;
GRANT INSERT (id,screening_id,company_name,source,contact_name,contact_email,contact_phone,
              screened_at,sync_status,outreach_status,contacted_at,last_email_sent_at)
    ON lead_screening_results TO utide_mail_app;
GRANT UPDATE (contact_name,contact_email,contact_phone,sync_status,updated_at,source,next_action,next_followup_at)
    ON lead_screening_results TO utide_mail_app;
GRANT USAGE, SELECT ON SEQUENCE lead_screening_results_id_seq TO utide_mail_app;

-- 复用既有导入批次/逐行追溯/预览确认存储；不新增联系人表或 journal 表。
-- 多联系人明细在 mail_import_rows.payload.contacts，目标 record_id 在 payload.sync_targets。
GRANT SELECT, INSERT ON mail_import_batches TO utide_mail_app;
GRANT UPDATE (state,result,confirmed_at,updated_at) ON mail_import_batches TO utide_mail_app;
GRANT SELECT, INSERT ON mail_import_rows TO utide_mail_app;
GRANT UPDATE (payload,updated_at) ON mail_import_rows TO utide_mail_app;
GRANT SELECT, INSERT, UPDATE ON mail_prospect_previews TO utide_mail_app;

-- 事务内复核身份/授权。
GRANT SELECT ON agent_users, user_resource_permissions TO utide_mail_app;

COMMIT;
