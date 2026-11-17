-- 评分模块“开发建议”历史（2026-11-17）
-- 最小迁移：只新增一张表，不改原21列、不改邮件主库、不新建CRM业务对象。
-- 每条记录对应一次具体评分结果；规则版本另存，不能用规则版本代替结果标识。
BEGIN;

CREATE TABLE IF NOT EXISTS mail_prospect_advice (
    id BIGSERIAL PRIMARY KEY,
    prospect_id BIGINT NOT NULL REFERENCES mail_prospects(id) ON DELETE CASCADE,
    -- 具体评分结果标识（可定位一次结果）；不是评级规则版本。
    result_id TEXT NOT NULL,
    -- 建议规则版本（next_step.version）与评级规则版本，仅供后端追溯。
    rule_version TEXT NOT NULL DEFAULT '',
    grading_rule_version TEXT NOT NULL DEFAULT '',
    basis JSONB NOT NULL DEFAULT '[]'::jsonb,
    cooperation_hypothesis TEXT NOT NULL DEFAULT '',
    hypothesis_status TEXT NOT NULL DEFAULT 'unconfirmed',
    verification_questions JSONB NOT NULL DEFAULT '[]'::jsonb,
    suggested_action JSONB NOT NULL DEFAULT '{}'::jsonb,
    progression_conditions JSONB NOT NULL DEFAULT '[]'::jsonb,
    -- 已有依据的来源定位（doc_id/url/quote），与 basis 同步保存，避免渲染时丢失。
    sources JSONB NOT NULL DEFAULT '[]'::jsonb,
    generated_at TIMESTAMPTZ NOT NULL,
    imported_by TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    -- 内容指纹用于幂等与“同一标识不同内容”冲突检测。
    fingerprint TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (prospect_id, result_id)
);
CREATE INDEX IF NOT EXISTS mail_prospect_advice_prospect_idx
    ON mail_prospect_advice (prospect_id, generated_at DESC, id DESC);

COMMIT;
