-- 打分分项落库迁移（草案，未在正式库执行）
-- 生成日期：2026-11-07
-- 关联代码：lead_scoring/（PROMPT_VERSION=V4，RULE_VERSION=lead-scoring-rule-v1）
-- 约束：只做 ALTER TABLE，不新建表，不改历史数据。
--
-- 为什么需要这张改动：
--   V3 只存总分和层级，无法解释"为什么是 A"，也无法在改阈值后复算历史线索。
--   V4 让模型输出 7 个维度分（有上限），总分与层级由代码计算；本迁移负责把
--   维度分、模型自评层级、规则版本和加权明细一起存下来。
--
-- 兼容性：未执行本脚本时，`app/screening/lead_screening_runner.py` 会自动探测列，
--   跳过这些字段的写入，不会报错。执行后同一份代码开始写入明细。
--
-- 执行前提：
--   1. 先在测试库执行并用文末校验语句确认列与约束生效；
--   2. 代码已切到 V4（否则会写出 V4 的分数配 V3 的标记）；
--   3. 生产执行前备份 lead_screening_results。

BEGIN;

ALTER TABLE lead_screening_results
    ADD COLUMN IF NOT EXISTS ai_score_demand_evidence SMALLINT,
    ADD COLUMN IF NOT EXISTS ai_score_product_fit SMALLINT,
    ADD COLUMN IF NOT EXISTS ai_score_closed_customer_similarity SMALLINT,
    ADD COLUMN IF NOT EXISTS ai_score_high_value_similarity SMALLINT,
    ADD COLUMN IF NOT EXISTS ai_score_expected_value SMALLINT,
    ADD COLUMN IF NOT EXISTS ai_score_repeat_channel SMALLINT,
    ADD COLUMN IF NOT EXISTS ai_score_contactability SMALLINT,
    ADD COLUMN IF NOT EXISTS ai_suggested_tier VARCHAR(20),
    ADD COLUMN IF NOT EXISTS scoring_rule_version VARCHAR(40),
    ADD COLUMN IF NOT EXISTS ai_score_breakdown JSONB;

-- 每个维度只能在自身满分区间内，防止代码回归时写入越界值。
ALTER TABLE lead_screening_results
    DROP CONSTRAINT IF EXISTS lsr_score_demand_evidence_check,
    ADD CONSTRAINT lsr_score_demand_evidence_check
        CHECK (ai_score_demand_evidence BETWEEN 0 AND 25),
    DROP CONSTRAINT IF EXISTS lsr_score_product_fit_check,
    ADD CONSTRAINT lsr_score_product_fit_check
        CHECK (ai_score_product_fit BETWEEN 0 AND 20),
    DROP CONSTRAINT IF EXISTS lsr_score_closed_similarity_check,
    ADD CONSTRAINT lsr_score_closed_similarity_check
        CHECK (ai_score_closed_customer_similarity BETWEEN 0 AND 15),
    DROP CONSTRAINT IF EXISTS lsr_score_high_value_similarity_check,
    ADD CONSTRAINT lsr_score_high_value_similarity_check
        CHECK (ai_score_high_value_similarity BETWEEN 0 AND 10),
    DROP CONSTRAINT IF EXISTS lsr_score_expected_value_check,
    ADD CONSTRAINT lsr_score_expected_value_check
        CHECK (ai_score_expected_value BETWEEN 0 AND 10),
    DROP CONSTRAINT IF EXISTS lsr_score_repeat_channel_check,
    ADD CONSTRAINT lsr_score_repeat_channel_check
        CHECK (ai_score_repeat_channel BETWEEN 0 AND 10),
    DROP CONSTRAINT IF EXISTS lsr_score_contactability_check,
    ADD CONSTRAINT lsr_score_contactability_check
        CHECK (ai_score_contactability BETWEEN 0 AND 10),
    -- 模型自评层级只做审计，取值仍受约束以免脏数据进统计。
    DROP CONSTRAINT IF EXISTS lsr_ai_suggested_tier_check,
    ADD CONSTRAINT lsr_ai_suggested_tier_check
        CHECK (
            ai_suggested_tier IS NULL
            OR ai_suggested_tier IN ('S', 'A', 'B', 'C', 'Exclude')
        );

COMMENT ON COLUMN lead_screening_results.ai_score_demand_evidence IS
    'V4 维度分：明确采购/需求证据，0-25';
COMMENT ON COLUMN lead_screening_results.ai_score_product_fit IS
    'V4 维度分：产品与应用匹配，0-20';
COMMENT ON COLUMN lead_screening_results.ai_score_closed_customer_similarity IS
    'V4 维度分：与成交客户画像相似度，0-15';
COMMENT ON COLUMN lead_screening_results.ai_score_high_value_similarity IS
    'V4 维度分：高价值客户相似度，0-10';
COMMENT ON COLUMN lead_screening_results.ai_score_expected_value IS
    'V4 维度分：预期商业价值，0-10';
COMMENT ON COLUMN lead_screening_results.ai_score_repeat_channel IS
    'V4 维度分：复购或渠道潜力，0-10';
COMMENT ON COLUMN lead_screening_results.ai_score_contactability IS
    'V4 维度分：可触达性，0-10';
COMMENT ON COLUMN lead_screening_results.ai_suggested_tier IS
    '模型自评层级，仅审计用，不参与下游决策';
COMMENT ON COLUMN lead_screening_results.scoring_rule_version IS
    '判定层级所用的规则版本；NULL 表示 V3 历史数据';
COMMENT ON COLUMN lead_screening_results.ai_score_breakdown IS
    '打分明细：维度分、每维理由、价值档位拆分、命中规则、缺失维度、告警';

-- 按规则版本筛选"需要复算"的历史线索时使用。
CREATE INDEX IF NOT EXISTS lsr_scoring_rule_version
    ON lead_screening_results (scoring_rule_version, ai_priority_score DESC);

-- ============================================================
-- 校验（执行后人工确认，预期返回 10 列、count = 10）
-- ============================================================

SELECT column_name, data_type
FROM information_schema.columns
WHERE table_name = 'lead_screening_results'
  AND column_name IN (
      'ai_score_demand_evidence',
      'ai_score_product_fit',
      'ai_score_closed_customer_similarity',
      'ai_score_high_value_similarity',
      'ai_score_expected_value',
      'ai_score_repeat_channel',
      'ai_score_contactability',
      'ai_suggested_tier',
      'scoring_rule_version',
      'ai_score_breakdown'
  )
ORDER BY column_name;

-- V3 历史数据应全部为 NULL；非 NULL 说明已有 V4 写入或手工改过。
SELECT COUNT(*) AS v3_rows
FROM lead_screening_results
WHERE scoring_rule_version IS NULL;

-- 分项分之和应与总分一致（V4 行才校验；V3 行为 NULL 自动跳过）。
SELECT COUNT(*) AS mismatched_rows
FROM lead_screening_results
WHERE scoring_rule_version IS NOT NULL
  AND ai_score_demand_evidence IS NOT NULL
  AND ai_priority_score IS DISTINCT FROM (
        ai_score_demand_evidence
      + ai_score_product_fit
      + ai_score_closed_customer_similarity
      + ai_score_high_value_similarity
      + ai_score_expected_value
      + ai_score_repeat_channel
      + ai_score_contactability
  );

COMMIT;
