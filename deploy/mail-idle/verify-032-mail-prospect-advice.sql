-- 032 迁移后校验（只读）
\echo '032 verify: table, columns, unique key'
DO $$
DECLARE missing TEXT;
BEGIN
    IF to_regclass('mail_prospect_advice') IS NULL THEN
        RAISE EXCEPTION 'mail_prospect_advice 未创建';
    END IF;
    SELECT string_agg(name, ',') INTO missing
    FROM (VALUES ('prospect_id'),('result_id'),('rule_version'),('grading_rule_version'),
                 ('basis'),('cooperation_hypothesis'),('hypothesis_status'),
                 ('verification_questions'),('suggested_action'),('progression_conditions'),
                 ('sources'),('generated_at'),('imported_by'),('fingerprint')) AS required(name)
    WHERE NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema=current_schema() AND table_name='mail_prospect_advice'
          AND column_name=required.name);
    IF missing IS NOT NULL THEN
        RAISE EXCEPTION 'mail_prospect_advice 缺少字段：%', missing;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_indexes
        WHERE schemaname=current_schema() AND tablename='mail_prospect_advice'
          AND indexdef ILIKE '%UNIQUE%' AND indexdef ILIKE '%result_id%') THEN
        RAISE EXCEPTION '缺少 (prospect_id,result_id) 唯一约束，重复导入将产生重复结果';
    END IF;
END $$;

SELECT COUNT(*) AS advice_rows FROM mail_prospect_advice;
SELECT COUNT(*) AS duplicate_result_ids
FROM (SELECT prospect_id,result_id FROM mail_prospect_advice
      GROUP BY prospect_id,result_id HAVING COUNT(*)>1) AS d;
