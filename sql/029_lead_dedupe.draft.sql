-- 线索池存量去重草案（未执行）
-- 生成日期：2026-11-06
-- 依赖：028_lead_pool_fields.draft.sql 已执行（需要 created_by / duplicate_flag /
--       duplicate_of_id / pool_status 四列存在）。
-- 原则：只做标记，不物理删除。触达历史挂在 lead_screening_results.id 上，
--       删行等于丢掉证据和邮件往返记录。

-- ============================================================
-- 0. 现状盘点（只读，可先跑）
-- ============================================================

-- 0.1 重复组总数与被牵连行数
WITH norm AS (
  SELECT id, lower(regexp_replace(company_name, '[[:space:][:punct:]]', '', 'g')) AS k
  FROM lead_screening_results
  WHERE company_name IS NOT NULL
), g AS (
  SELECT k, count(*) AS rows FROM norm GROUP BY k HAVING count(*) > 1
)
SELECT count(*) AS dup_groups,
       sum(rows) AS rows_in_groups,
       sum(rows) - count(*) AS redundant_rows
FROM g;

-- 0.2 逐组看：谁的、有没有客户关联、有没有邮箱
WITH norm AS (
  SELECT id, company_name, created_by, outreach_owner_userid AS owner,
         crm_customer_record_id, contact_email,
         lower(regexp_replace(company_name, '[[:space:][:punct:]]', '', 'g')) AS k
  FROM lead_screening_results
  WHERE company_name IS NOT NULL
)
SELECT k,
       count(*) AS rows,
       count(DISTINCT created_by) AS creators,
       string_agg(DISTINCT created_by, ', ') AS creator_list,
       count(*) FILTER (WHERE crm_customer_record_id IS NOT NULL) AS with_customer,
       count(*) FILTER (WHERE coalesce(contact_email, '') <> '') AS with_email,
       min(id) AS first_id, max(id) AS last_id
FROM norm
GROUP BY k HAVING count(*) > 1
ORDER BY rows DESC, k
LIMIT 100;

-- 0.3 跨创建人的同名组（按设计允许并存，只标疑似，不合并）
WITH norm AS (
  SELECT lower(regexp_replace(company_name, '[[:space:][:punct:]]', '', 'g')) AS k,
         created_by
  FROM lead_screening_results
  WHERE company_name IS NOT NULL
)
SELECT k, count(DISTINCT created_by) AS creators, count(*) AS rows
FROM norm
GROUP BY k
HAVING count(DISTINCT created_by) > 1
ORDER BY creators DESC, rows DESC;

-- ============================================================
-- 1. 标记重复（同一创建人名下保留一条主记录）
-- ============================================================

-- 主记录优先级：已关联客户 > 有联系邮箱 > AI 评分高 > id 早
WITH cand AS (
  SELECT id,
         created_by,
         (crm_customer_record_id IS NOT NULL) AS has_cust,
         (coalesce(contact_email, '') <> '') AS has_email,
         coalesce(ai_priority_score, 0) AS score,
         lower(regexp_replace(company_name, '[[:space:][:punct:]]', '', 'g')) AS k
  FROM lead_screening_results
  WHERE company_name IS NOT NULL
), ranked AS (
  SELECT id,
         first_value(id) OVER (
           PARTITION BY k, created_by
           ORDER BY has_cust DESC, has_email DESC, score DESC, id ASC
         ) AS keep_id,
         row_number() OVER (
           PARTITION BY k, created_by
           ORDER BY has_cust DESC, has_email DESC, score DESC, id ASC
         ) AS rn
  FROM cand
)
UPDATE lead_screening_results t
SET duplicate_flag = 'unique',
    duplicate_of_id = r.keep_id,
    pool_status = 'dropped',
    disqualify_reason = 'duplicate'
FROM ranked r
WHERE t.id = r.id
  AND r.rn > 1;

-- ============================================================
-- 2. 跨创建人的同名行只标疑似，不合并
-- ============================================================

WITH multi AS (
  SELECT lower(regexp_replace(company_name, '[[:space:][:punct:]]', '', 'g')) AS k
  FROM lead_screening_results
  WHERE company_name IS NOT NULL
  GROUP BY 1
  HAVING count(DISTINCT created_by) > 1
)
UPDATE lead_screening_results t
SET duplicate_flag = 'suspected'
FROM multi m
WHERE t.duplicate_flag IN ('unchecked', 'none')
  AND lower(regexp_replace(t.company_name, '[[:space:][:punct:]]', '', 'g')) = m.k;

-- ============================================================
-- 3. 校验（必须返回 0 行才能建唯一索引）
-- ============================================================

SELECT name_key, created_by, count(*) AS rows
FROM lead_screening_results
WHERE name_key IS NOT NULL
  AND id NOT IN (SELECT id FROM lead_screening_results WHERE duplicate_of_id IS NOT NULL)
GROUP BY 1, 2
HAVING count(*) > 1;

-- ============================================================
-- 4. 回滚（只回滚标记，不动业务字段）
-- ============================================================

-- UPDATE lead_screening_results
-- SET duplicate_flag = 'unchecked', duplicate_of_id = NULL,
--     pool_status = 'unrouted', disqualify_reason = NULL
-- WHERE disqualify_reason = 'duplicate';

-- ============================================================
-- 5. 入池查重（防再生）
-- ============================================================

-- 建议在写入链路里前置判断，而不是等事后清理：
--   SELECT id FROM lead_screening_results
--   WHERE name_key = crm_name_key($1) AND created_by = $2 LIMIT 1;
-- 命中则拒绝写入并返回既有 id，让调用方转为"补充资料"而不是"新建一行"。
