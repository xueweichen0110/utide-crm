-- 通用 XLSX 名单整合导入（2026-11-17）
-- 只新增导入批次/逐行结果两张表，并给待触达对象增加扩展资料列。
-- 不新增逐单元格碎片表：扩展资料按批次/工作表/行/列保存在 extended_data(JSONB)。
-- 不创建CRM客户/联系人/线索/销售活动/商机，不生成或发送邮件。
BEGIN;

-- 扩展资料：原列名、原值、位置、来源指纹；append-only，按导入批次追加。
ALTER TABLE mail_prospects
    ADD COLUMN IF NOT EXISTS extended_data JSONB NOT NULL DEFAULT '{}'::jsonb;

CREATE SEQUENCE IF NOT EXISTS mail_import_batch_seq;

CREATE TABLE IF NOT EXISTS mail_import_batches (
    batch_code TEXT PRIMARY KEY,
    actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    operation TEXT NOT NULL DEFAULT 'import_roster'
        CHECK (operation = 'import_roster'),
    -- 原文件身份：同一文件可追溯；file_id 指向本人附件，不复制、不绕过授权。
    file_id TEXT NOT NULL DEFAULT '',
    file_sha256 TEXT NOT NULL,
    filename TEXT NOT NULL,
    file_bytes BIGINT NOT NULL DEFAULT 0,
    source_name TEXT NOT NULL DEFAULT '',
    sheet_count INTEGER NOT NULL DEFAULT 0,
    row_count INTEGER NOT NULL DEFAULT 0,
    -- 绑定预览时的映射/选项/计划哈希；确认时逐项比对，任一变化旧令牌失效。
    mapping_hash TEXT NOT NULL,
    options_hash TEXT NOT NULL,
    plan_hash TEXT NOT NULL,
    plan JSONB NOT NULL DEFAULT '{}'::jsonb,
    mapping_hints JSONB NOT NULL DEFAULT '{}'::jsonb,
    summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    destinations JSONB NOT NULL DEFAULT '{}'::jsonb,
    -- 复用的既有解析缓存摘要；未缓存时不触发新的外部解析。
    document_parse JSONB NOT NULL DEFAULT '{}'::jsonb,
    state TEXT NOT NULL DEFAULT 'preview'
        CHECK (state IN ('preview', 'imported', 'partially_failed', 'cancelled')),
    result JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    confirmed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS mail_import_batches_actor_idx
    ON mail_import_batches (actor_userid, created_at DESC);
CREATE INDEX IF NOT EXISTS mail_import_batches_file_idx
    ON mail_import_batches (actor_userid, file_sha256, created_at DESC);

CREATE TABLE IF NOT EXISTS mail_import_rows (
    id BIGSERIAL PRIMARY KEY,
    batch_code TEXT NOT NULL REFERENCES mail_import_batches(batch_code) ON DELETE CASCADE,
    sheet TEXT NOT NULL,
    row_number INTEGER NOT NULL,
    kind TEXT NOT NULL,
    state TEXT NOT NULL
        CHECK (state IN ('pending', 'created', 'reused', 'skipped', 'candidate', 'failed')),
    prospect_id BIGINT REFERENCES mail_prospects(id),
    prospect_code TEXT NOT NULL DEFAULT '',
    external_code TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (batch_code, sheet, row_number, kind)
);
CREATE INDEX IF NOT EXISTS mail_import_rows_batch_idx
    ON mail_import_rows (batch_code, state);
CREATE INDEX IF NOT EXISTS mail_import_rows_prospect_idx
    ON mail_import_rows (prospect_id);

-- 预览操作类型增加 import_roster；保留原有三种录入操作。
DO $$
DECLARE constraint_name TEXT;
BEGIN
    FOR constraint_name IN
        SELECT conname FROM pg_constraint
        WHERE conrelid = 'mail_prospect_previews'::regclass AND contype = 'c'
          AND pg_get_constraintdef(oid) LIKE '%operation%'
    LOOP
        EXECUTE format('ALTER TABLE mail_prospect_previews DROP CONSTRAINT %I', constraint_name);
    END LOOP;
    ALTER TABLE mail_prospect_previews ADD CONSTRAINT mail_prospect_previews_operation_check
        CHECK (operation IN ('create', 'append_contact', 'update', 'import_roster'));
END $$;

COMMIT;
