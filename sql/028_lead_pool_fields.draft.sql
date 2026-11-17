-- 线索池字段迁移草案（未执行）— 无新建表版本
-- 生成日期：2026-11-06
-- 约束：只做 ALTER TABLE / 函数 / 索引，不新建任何表。
-- 区域规则、时限策略、节假日均走配置，不落库（见文件末尾说明）。
-- 执行前提：先在测试库跑通，确认 4 段校验结果后再上正式库。
-- 顺序不可颠倒：函数 → 抽查 → 加列 → 回填 → 校验 → 建唯一索引。

-- ============================================================
-- 0. 归一化函数（先定义，后面的核对和回填都要用）
-- ============================================================

CREATE OR REPLACE FUNCTION crm_name_key(txt text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT nullif(
    regexp_replace(
      lower(
        regexp_replace(
          coalesce(txt, ''),
          '\m(inc|llc|ltd|limited|corp|corporation|company|co|gmbh|srl|bv|nv|plc|llp|lp|group|holdings|industries|international)\M\.?',
          '', 'gi'
        )
      ),
      '[[:space:][:punct:]]|（|）|【|】|·|、|，|。|－|—',
      '', 'g'
    ),
    ''
  );
$$;

COMMENT ON FUNCTION crm_name_key(text) IS
  '公司名归一化键：去法律后缀、去标点空格、转小写。中英文通用，中文名保留全部汉字。';

-- 抽查函数效果，人工确认后再继续
SELECT company_name, crm_name_key(company_name) AS key
FROM lead_screening_results
ORDER BY random()
LIMIT 20;

-- ============================================================
-- 1. 现状核对（不依赖新增字段，加列前就能跑）
-- ============================================================

-- 1.1 现有列清单，确认 name_key / created_by 确实不存在
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = 'lead_screening_results'
ORDER BY ordinal_position;

-- 1.2 现有字段里已经能看出的重复（按公司名归一化近似，按归属分组）
SELECT crm_name_key(company_name) AS approx_key,
       outreach_owner_userid,
       count(*) AS rows,
       min(company_name) AS sample
FROM lead_screening_results
GROUP BY 1, 2
HAVING count(*) > 1
ORDER BY rows DESC
LIMIT 50;

-- ============================================================
-- 2. 加列（不新建表，全部挂在线索表上）
-- ============================================================

ALTER TABLE lead_screening_results
  ADD COLUMN IF NOT EXISTS industry varchar(100),
  ADD COLUMN IF NOT EXISTS country_code char(2),
  ADD COLUMN IF NOT EXISTS state_code varchar(10),
  ADD COLUMN IF NOT EXISTS city varchar(100),
  ADD COLUMN IF NOT EXISTS name_key text,
  ADD COLUMN IF NOT EXISTS website_host text,
  ADD COLUMN IF NOT EXISTS evidence_url text,
  ADD COLUMN IF NOT EXISTS verification_status varchar(30) DEFAULT 'pending',
  ADD COLUMN IF NOT EXISTS verified_at timestamptz,
  ADD COLUMN IF NOT EXISTS created_by varchar(100) NOT NULL DEFAULT 'system',
  ADD COLUMN IF NOT EXISTS duplicate_flag varchar(20) DEFAULT 'unchecked',
  ADD COLUMN IF NOT EXISTS duplicate_of_id bigint,
  ADD COLUMN IF NOT EXISTS pool_status varchar(20) NOT NULL DEFAULT 'unrouted',
  ADD COLUMN IF NOT EXISTS assigned_userid varchar(100),
  ADD COLUMN IF NOT EXISTS assigned_at timestamptz,
  ADD COLUMN IF NOT EXISTS sla_due_at timestamptz,
  ADD COLUMN IF NOT EXISTS territory_code varchar(50),
  ADD COLUMN IF NOT EXISTS route_basis varchar(30),
  ADD COLUMN IF NOT EXISTS geo_confidence numeric(4,3),
  ADD COLUMN IF NOT EXISTS recycle_count integer NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS last_recycled_at timestamptz,
  ADD COLUMN IF NOT EXISTS last_owner_userid varchar(100),
  ADD COLUMN IF NOT EXISTS disqualify_reason varchar(200);

ALTER TABLE lead_screening_results
  ADD CONSTRAINT lsq_pool_status_check CHECK (
    pool_status IN ('unrouted', 'assigned', 'working', 'converted', 'dropped', 'frozen'));

-- territory_code 用配置里的区域编码（如 us-east），不建区域表
COMMENT ON COLUMN lead_screening_results.territory_code IS
  '命中的区域编码，对应 app/crm/territory_rules.json 或企微区域规则表，不是外键';

-- last_owner_userid 用于"回池后不再分给原销售"，替代独立分配历史表
COMMENT ON COLUMN lead_screening_results.last_owner_userid IS
  '上一任归属，回池冷却期内排除该销售；只有最近一次，完整改派链路见 agent_audit_log';

-- ============================================================
-- 3. 回填
-- ============================================================

-- 3.1 名称键
UPDATE lead_screening_results
SET name_key = crm_name_key(company_name)
WHERE name_key IS NULL AND company_name IS NOT NULL;

-- 3.2 官网域名（用于跨名称去重）
UPDATE lead_screening_results
SET website_host = lower(
  regexp_replace(
    regexp_replace(coalesce(company_website, ''), '^https?://', ''),
    '^www\.|/.*$', '', 'g'
  )
)
WHERE website_host IS NULL AND coalesce(company_website, '') <> '';

-- 3.3 归属：把现有 owner 迁进新列，避免两列并存
UPDATE lead_screening_results
SET assigned_userid = outreach_owner_userid,
    pool_status = CASE
      WHEN crm_relationship IN ('已转客户', 'converted') THEN 'converted'
      ELSE 'assigned'
    END,
    assigned_at = coalesce(contacted_at, now())
WHERE outreach_owner_userid IS NOT NULL
  AND assigned_userid IS NULL;

-- 3.4 创建人：优先按现有归属回填，不要一律写 'system'
--     若全填 'system'，唯一索引 (name_key, created_by) 会把所有历史重复压到
--     同一个创建人名下，等于强制全量合并，销售会丢掉"我这条线索"。
UPDATE lead_screening_results
SET created_by = outreach_owner_userid
WHERE created_by = 'system'
  AND outreach_owner_userid IS NOT NULL;

-- 3.5 重复标记不做回填
--     现有 PG 表没有对应的"重复标记"列（企微表上有，库内没有），
--     历史行保持 duplicate_flag='unchecked'，由 029 查重脚本统一标注。

-- ============================================================
-- 4. 校验（这一段跑完再决定是否建唯一索引）
-- ============================================================

-- 4.1 同一创建人名下的重复（会阻塞唯一索引）
SELECT name_key, created_by, count(*) AS rows
FROM lead_screening_results
WHERE name_key IS NOT NULL
GROUP BY 1, 2
HAVING count(*) > 1
ORDER BY rows DESC;

-- 4.2 跨创建人的同公司（不阻塞，但要标出来）
SELECT name_key, count(DISTINCT created_by) AS creators, count(*) AS rows
FROM lead_screening_results
WHERE name_key IS NOT NULL
GROUP BY 1
HAVING count(DISTINCT created_by) > 1
ORDER BY creators DESC, rows DESC;

-- 4.3 名称不同但域名相同的（最容易被漏掉的重复）
SELECT website_host, count(*) AS rows,
       string_agg(DISTINCT company_name, ' | ') AS names
FROM lead_screening_results
WHERE website_host IS NOT NULL AND website_host <> ''
GROUP BY 1
HAVING count(*) > 1
ORDER BY rows DESC;

-- 4.4 归一化后为空的（中文名或异常字符导致）
SELECT count(*) FROM lead_screening_results
WHERE name_key IS NULL AND coalesce(company_name, '') <> '';

-- ============================================================
-- 5. 索引（4.1 返回 0 行才建唯一索引）
-- ============================================================

CREATE UNIQUE INDEX IF NOT EXISTS lsq_name_key_creator
  ON lead_screening_results(name_key, created_by)
  WHERE name_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS lsq_website_host
  ON lead_screening_results(website_host)
  WHERE website_host IS NOT NULL AND website_host <> '';

CREATE INDEX IF NOT EXISTS lsq_unrouted
  ON lead_screening_results(ai_priority_score DESC)
  WHERE pool_status = 'unrouted';

CREATE INDEX IF NOT EXISTS lsq_sla
  ON lead_screening_results(sla_due_at)
  WHERE pool_status IN ('assigned', 'working');

CREATE INDEX IF NOT EXISTS lsq_owner
  ON lead_screening_results(assigned_userid, sla_due_at)
  WHERE pool_status IN ('assigned', 'working');

-- ============================================================
-- 6. 无新建表的代价（写在这里，避免以后当成遗漏）
-- ============================================================
--
-- 1) 区域规则放 app/crm/territory_rules.json（或企微"区域规则"智能表格）
--    代价：改区域要改配置再发版；销售不能自助维护。若区域频繁调整，
--    建议改用企微表作为规则源，系统定时读取缓存，仍然不需要 PG 新表。
--
-- 2) 改派历史只保留最近一次（last_owner_userid 等三列）
--    代价：无法回答"这条线索一共换过几个人、每次为什么换"。
--    缓解：改派时把快照写进 agent_audit_log.command_text（JSON 字符串），
--    可查但不可按字段聚合。
--
-- 3) 时限策略是常量配置（app/crm/sla_policy.py 或 json）
--    代价：调 7 天/14 天要发版。若业务会按季度调，需接受这一点。
--
-- 4) 节假日用 Python holidays 库按国家代码计算，不落库
--    代价：冷门国家覆盖不全；跨境节假日（如中东周五周六）需手工补例外。
--
-- 5) 没有独立任务表，"下一步"仍取活动/商机上的 next_action
--    代价：无法区分"已安排"和"已做完"，逾期只能按日期算，改派无留痕。
--    这是放弃 crm_tasks 的主要损失，需业务方确认可接受。
