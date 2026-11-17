-- 公司多来源标签（2026-11-17）
-- 一家公司可有多个来源；同来源重复导入保留每次记录，统计时按来源+公司去重。
-- 不合并不同主体，不创建CRM客户/联系人/线索。
BEGIN;

CREATE TABLE IF NOT EXISTS mail_prospect_sources (
    id BIGSERIAL PRIMARY KEY,
    prospect_id BIGINT NOT NULL REFERENCES mail_prospects(id) ON DELETE CASCADE,
    -- 稳定来源ID（经别名归一），用于统计分组；source_name 只用于展示。
    source_id TEXT NOT NULL,
    source_name TEXT NOT NULL DEFAULT '',
    -- 原记录标识与内部导入批次，仅用于追溯/防重，用户查询不必提供。
    source_ref TEXT NOT NULL DEFAULT '',
    import_batch_id TEXT NOT NULL DEFAULT '',
    imported_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    imported_by TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (prospect_id, source_id, source_ref, import_batch_id)
);
CREATE INDEX IF NOT EXISTS mail_prospect_sources_source_idx
    ON mail_prospect_sources (source_id, prospect_id);
CREATE INDEX IF NOT EXISTS mail_prospect_sources_prospect_idx
    ON mail_prospect_sources (prospect_id, imported_at DESC, id DESC);

-- 回填旧单来源字段；重复执行不会重复插入。来源ID仍会在报告层按别名归一。
INSERT INTO mail_prospect_sources
    (prospect_id, source_id, source_name, source_ref, import_batch_id,
     imported_at, imported_by, evidence)
SELECT id,
       LOWER(REGEXP_REPLACE(BTRIM(source_id), '[[:space:]_./-]+', '', 'g')),
       source_id, source_ref, import_batch_id, created_at, created_by,
       '{"backfilled":true,"from":"mail_prospects"}'::jsonb
FROM mail_prospects
WHERE BTRIM(source_id) <> ''
ON CONFLICT (prospect_id, source_id, source_ref, import_batch_id) DO NOTHING;

COMMIT;
