-- 正式库 utide_crm 的版本化升级（线索 + 邮件 + 批次 + 权限支撑结构）。
-- 只允许由 scripts/migrate_mail_production.py 在副本演练通过后执行；本文件不含事务控制，由运行器把每个版本包在一个事务里。
-- 与测试版 015/016/018/019 的差异（刻意为之）：
--   1) 不含任何人员、角色或授权数据（不写 agent_users，不发 mail/crm 权限），授权另行按最小权限单独执行；
--   2) 不新建 customer_email_interactions_message_id_key 的替代约束，也不在这里删除该全局唯一约束，删除单独放行在 021；
--   3) 全部对象与列都不带 IF NOT EXISTS：已存在同名对象或同名列时直接报错，禁止用 IF NOT EXISTS 掩盖异构结构；
--   4) 目标库硬校验为 utide_crm，_test/_dev 一律拒绝。
DO $$
DECLARE
    missing TEXT;
    kind "char";
BEGIN
    IF current_database() <> 'utide_crm' AND NOT (
        current_database() ~ '_(rehearsal|copy)$'
        AND COALESCE(current_setting('utide.mail_rehearsal', true), '') = 'on'
    ) THEN
        RAISE EXCEPTION '本迁移只允许 utide_crm，当前库为 %', current_database();
    END IF;
    SELECT string_agg(n, ', ' ORDER BY n) INTO missing
      FROM unnest(ARRAY['agent_users','customers','contacts','customer_candidates',
                        'lead_screening_results','customer_email_interactions','outreach_email_events']) AS t(n)
     WHERE to_regclass(n) IS NULL;
    IF missing IS NOT NULL THEN
        RAISE EXCEPTION '缺少发布前置对象：%', missing;
    END IF;
    IF to_regclass('mail_pilot_messages') IS NOT NULL THEN
        SELECT relkind INTO kind FROM pg_class WHERE oid = to_regclass('mail_pilot_messages');
        IF kind <> 'v' THEN
            RAISE EXCEPTION 'mail_pilot_messages 已存在且不是视图（relkind=%），须先核对处理', kind;
        END IF;
    END IF;
END $$;

-- 1. 权限支撑、防重放与资源审计（结构同 015 schema-only，无数据）
CREATE TABLE user_resource_permissions (
    wecom_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    resource TEXT NOT NULL CHECK (resource IN ('crm', 'ai_crm', 'intelligence') OR resource LIKE 'mail:%'),
    scope TEXT NOT NULL CHECK (scope IN ('read_own', 'read_all', 'write_own', 'write_all', 'admin')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (wecom_userid, resource, scope)
);
CREATE TABLE access_request_nonces (
    nonce TEXT PRIMARY KEY,
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX access_request_nonces_expiry ON access_request_nonces(expires_at);
CREATE TABLE resource_access_audit (
    id BIGSERIAL PRIMARY KEY,
    wecom_userid TEXT,
    resource TEXT NOT NULL,
    action TEXT NOT NULL,
    outcome TEXT NOT NULL,
    request_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX resource_access_audit_user_time ON resource_access_audit(wecom_userid, created_at DESC);

-- 2. 扩展原邮件正文表：保留全部历史正文与既有列，不复制第二份邮件表
--    message_id 保持可空（同步把 Message-ID 可能缺失的信件也落库）；全局唯一约束的删除见 021
ALTER TABLE customer_email_interactions
    ALTER COLUMN message_id DROP NOT NULL,
    ADD COLUMN actor_userid TEXT REFERENCES agent_users(wecom_userid),
    ADD COLUMN folder TEXT,
    ADD COLUMN uidvalidity BIGINT,
    ADD COLUMN uid BIGINT,
    ADD COLUMN logical_key TEXT,
    ADD COLUMN refs JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN event_kind TEXT,
    ADD COLUMN ingest_mode TEXT CHECK (ingest_mode IN ('backfill', 'live')),
    ADD COLUMN lead_id BIGINT REFERENCES lead_screening_results(id),
    ADD COLUMN match_status TEXT NOT NULL DEFAULT 'unmatched';
-- 遗留行三列为 NULL，不受唯一索引约束；应用写入路径与测试库一致
CREATE UNIQUE INDEX cei_pilot_uid_key
    ON customer_email_interactions(actor_userid, mailbox, folder, uidvalidity, uid);
CREATE INDEX cei_pilot_owner_idx ON customer_email_interactions(actor_userid, mailbox, id DESC);
CREATE INDEX cei_pilot_mid_idx ON customer_email_interactions(actor_userid, mailbox, message_id);

-- 3. 同步断点与草稿操作（不新增第二个邮件监听）
CREATE TABLE mail_pilot_sync (
    actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    mailbox TEXT NOT NULL,
    folder TEXT NOT NULL,
    uidvalidity BIGINT,
    last_uid BIGINT NOT NULL DEFAULT 0,
    since_date DATE,
    backfill BOOLEAN NOT NULL DEFAULT TRUE,
    requested BOOLEAN NOT NULL DEFAULT TRUE,
    synced_at TIMESTAMPTZ,
    last_error TEXT,
    PRIMARY KEY (actor_userid, mailbox, folder)
);
CREATE TABLE mail_pilot_actions (
    id UUID PRIMARY KEY,
    actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    mailbox TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    dedupe_hash TEXT NOT NULL,
    payload JSONB NOT NULL,
    target_hash TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending'
        CHECK (state IN ('pending','creating','draft_created','outcome_unknown','cancelled','failed')),
    result TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (actor_userid, mailbox, dedupe_hash)
);

-- 4. 业务线索：独立于 customers，保留旧筛选与候选关联，不重分配历史归属
CREATE TABLE leads (
    id BIGSERIAL PRIMARY KEY,
    company_name TEXT NOT NULL,
    name_key TEXT NOT NULL,
    website TEXT NOT NULL DEFAULT '',
    website_host TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,
    salesperson_userid TEXT NOT NULL,
    created_by TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','converted','closed')),
    do_not_contact BOOLEAN NOT NULL DEFAULT FALSE,
    screening_id BIGINT UNIQUE REFERENCES lead_screening_results(id),
    candidate_id BIGINT UNIQUE REFERENCES customer_candidates(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX leads_owner ON leads(salesperson_userid, id);
CREATE INDEX leads_name ON leads(name_key);
CREATE INDEX leads_host ON leads(website_host) WHERE website_host <> '';
CREATE TABLE lead_contacts (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL REFERENCES leads(id),
    contact_name VARCHAR(255) NOT NULL DEFAULT '',
    email VARCHAR(255) NOT NULL,
    source TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (lead_id, email),
    CHECK (email = LOWER(BTRIM(email)))
);
CREATE INDEX lead_contacts_email ON lead_contacts(email);
CREATE TABLE lead_conversions (
    lead_id BIGINT PRIMARY KEY REFERENCES leads(id),
    actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    token_hash TEXT NOT NULL UNIQUE,
    snapshot_hash TEXT NOT NULL,
    reason TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('pending','applied')),
    customer_id BIGINT REFERENCES customers(id),
    contact_map JSONB NOT NULL DEFAULT '{}',
    confirmed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK ((state = 'applied') = (customer_id IS NOT NULL))
);
-- 邮件侧新增业务线索关联；旧 lead_id 继续指向 lead_screening_results，两类ID不混用
ALTER TABLE customer_email_interactions
    ADD COLUMN business_lead_id BIGINT REFERENCES leads(id);
CREATE INDEX cei_business_lead ON customer_email_interactions(business_lead_id)
    WHERE business_lead_id IS NOT NULL;
ALTER TABLE outreach_email_events
    ALTER COLUMN lead_id DROP NOT NULL,
    ADD COLUMN business_lead_id BIGINT REFERENCES leads(id),
    ADD CONSTRAINT outreach_event_one_lead CHECK (num_nonnulls(lead_id, business_lead_id) = 1);
CREATE UNIQUE INDEX outreach_business_event
    ON outreach_email_events(mailbox, message_id, business_lead_id)
    WHERE business_lead_id IS NOT NULL;

-- 5. 邮件批次（XLSX 名单）
CREATE TABLE mail_batches (
    id UUID PRIMARY KEY,
    actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    mailbox TEXT NOT NULL,
    filename TEXT NOT NULL,
    sheet TEXT NOT NULL,
    file_hash TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'preview'
        CHECK (state IN ('preview','generating','ready','review','saving','done')),
    confirmation TEXT UNIQUE,
    expires_at TIMESTAMPTZ,
    snapshot JSONB,
    binding_hash TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (actor_userid, mailbox, file_hash, sheet)
);
CREATE INDEX mail_batches_owner ON mail_batches(actor_userid, mailbox, created_at);
CREATE TABLE mail_batch_items (
    id BIGSERIAL PRIMARY KEY,
    batch_id UUID NOT NULL REFERENCES mail_batches(id),
    row_number INTEGER NOT NULL,
    input JSONB NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('ready','invalid','duplicate','needs_review','generating',
        'suggested','excluded','skipped','failed','saving','draft_created','outcome_unknown')),
    error TEXT NOT NULL DEFAULT '',
    target_id BIGINT REFERENCES leads(id),
    subject TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    facts_version TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 1,
    action_id UUID REFERENCES mail_pilot_actions(id),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (batch_id, row_number)
);

-- 6. 兼容查询视图：不存第二份正文；未归属的历史邮件不暴露给销售；末尾追加 business_lead_id，旧列顺序与语义不变
CREATE OR REPLACE VIEW mail_pilot_messages AS
SELECT id, actor_userid, mailbox, folder, uidvalidity, uid, message_id, logical_key,
    CASE direction WHEN 'inbound' THEN 'received' WHEN 'outbound' THEN 'sent' END AS direction,
    COALESCE(sender_email, '') AS sender,
    COALESCE(recipient_emails, '{}'::text[]) AS recipients,
    COALESCE(subject, '') AS subject,
    COALESCE(body_text, '') AS body,
    refs,
    COALESCE(CASE direction WHEN 'outbound' THEN sent_at ELSE received_at END, created_at) AS occurred_at,
    event_kind, ingest_mode, lead_id, customer_id, match_status, created_at, business_lead_id
FROM customer_email_interactions
WHERE actor_userid IS NOT NULL;
