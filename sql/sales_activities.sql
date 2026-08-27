-- ============================================================
-- 销售活动表 (sales_activities)
-- 关联客户、联系人、商机，记录每一次销售互动
-- ============================================================

CREATE TABLE sales_activities (
    id BIGSERIAL PRIMARY KEY,

    -- 基础标识
    activity_code VARCHAR(50) UNIQUE NOT NULL,           -- 活动编号
    activity_date DATE,                                  -- 活动日期
    salesperson VARCHAR(100),                            -- 销售人员
    activity_type VARCHAR(100),                          -- 活动类型（如拜访、电话、邮件等）
    sales_team VARCHAR(100),                             -- 销售团队
    sales_team_lead VARCHAR(100),                        -- 销售团队负责人

    -- 关联对象
    customer_id BIGINT REFERENCES customers(id),         -- 客户（主关联）
    customer_code VARCHAR(50),                           -- 客户编号（冗余，便于查看）
    contact_id BIGINT REFERENCES contacts(id),           -- 联系人（可选）
    opportunity_id BIGINT REFERENCES opportunities(id),  -- 商机（可选）

    -- 渠道与来源
    channel VARCHAR(100),                                -- 渠道
    lead_source VARCHAR(100),                            -- 线索来源

    -- 活动内容
    subject TEXT,                                        -- 主题
    customer_requirement TEXT,                           -- 客户需求描述
    demand_unit VARCHAR(50),                             -- 客户需求单位
    demand_quantity NUMERIC(14,3),                       -- 客户需求数量

    -- 报价相关
    target_unit_price NUMERIC(14,4),                     -- 目标单价
    target_currency VARCHAR(10),                         -- 目标单价币种
    is_quoted BOOLEAN DEFAULT FALSE,                     -- 是否已报价
    quote_unit VARCHAR(50),                              -- 报价单位
    quote_currency VARCHAR(10),                          -- 报价币种
    expected_order_amount NUMERIC(14,2),                 -- 预计成交金额

    -- 竞争与障碍
    main_competitor TEXT,                                -- 主要竞争对手
    main_obstacle TEXT,                                  -- 主要障碍

    -- 下一步与跟进
    next_action TEXT,                                    -- 下一步行动
    next_followup_date DATE,                             -- 下一次跟进日期

    -- 结果与状态
    lost_reason TEXT,                                    -- 输单原因
    pause_reason TEXT,                                   -- 暂停原因
    duration_minutes INTEGER,                            -- 耗时（分钟）
    is_effective BOOLEAN DEFAULT TRUE,                   -- 是否有效活动

    -- 样品与产品
    is_sample_sent BOOLEAN DEFAULT FALSE,                -- 是否已送样
    sample_quantity_mg NUMERIC(14,3),                    -- 累计样品数量（mg）
    related_product VARCHAR(255),                        -- 关联产品
    product_record_code VARCHAR(50),                     -- 产品记录编号
    product_positioning VARCHAR(100),                    -- 产品商业定位
    global_target_market VARCHAR(100),                   -- 全球目标市场
    product_dev_status VARCHAR(100),                     -- 产品开发状态
    sales_risk_note TEXT,                                -- 销售风险提示
    us_regulatory_status VARCHAR(100),                   -- 美国法规状态
    product_default_currency VARCHAR(10),                -- 产品默认单价币种
    regulatory_risk_level VARCHAR(50),                   -- 当前法规风险等级
    product_shelf_life VARCHAR(50),                      -- 产品保质期

    -- 关联记录（用于追溯）
    followup_record_id VARCHAR(100),                     -- 对应跟进记录
    related_followup_id VARCHAR(100),                    -- 关联跟进
    related_sample_application_id VARCHAR(100),          -- 关联样品申请
    related_order_id VARCHAR(100),                       -- 关联订单
    cumulative_order_qty_g NUMERIC(14,3),                -- 累计订单数量（g）
    cumulative_order_amount NUMERIC(14,2),               -- 累计订单金额

    -- 备注
    notes TEXT,                                          -- 备注

    -- 同步相关字段（用于企业微信智能表格同步）
    wecom_record_id VARCHAR(100),
    sync_status VARCHAR(20) DEFAULT 'pending',
    last_synced_at TIMESTAMPTZ,
    sync_error TEXT,

    -- 审计字段
    created_by VARCHAR(100),
    updated_by VARCHAR(100),
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================
-- 辅助查询（用于验证表结构）
-- ============================================================

-- 查看当前数据库和模式
SELECT current_database(), current_schema();

-- 确认表已创建
SELECT table_schema, table_name
FROM information_schema.tables
WHERE table_name = 'sales_activities';

-- 查看表结构（字段顺序）
SELECT column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_name = 'sales_activities'
ORDER BY ordinal_position;

-- 查看所有数据（空表）
SELECT * FROM sales_activities;

-- 查看关键同步字段
SELECT
    id,
    activity_code,
    activity_date,
    salesperson,
    customer_code,
    wecom_record_id,
    sync_status
FROM sales_activities;

-- ============================================================
-- 字段修改示例（如有需要）
-- ============================================================

-- 示例：新增字段（如果需要）
-- ALTER TABLE sales_activities ADD COLUMN new_field VARCHAR(100);

-- 示例：重置某条记录的同步状态（用于测试）
-- UPDATE sales_activities
-- SET
--     sync_status = 'pending',
--     sync_error = NULL
-- WHERE activity_code = 'ACT-001';

-- 示例：更新某条记录并触发重新同步
-- UPDATE sales_activities
-- SET
--     subject = '新主题',
--     sync_status = 'pending'
-- WHERE activity_code = 'ACT-001';