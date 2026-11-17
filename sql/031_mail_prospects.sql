-- 邮件跟进工作台：待触达对象、实验关联与投影状态（2026-11-17）
-- 待触达对象在尚未发信时保存，不伪造一封邮件，也不创建CRM客户/线索/联系人/活动/商机。
BEGIN;

CREATE SEQUENCE IF NOT EXISTS mail_prospect_seq;

CREATE TABLE IF NOT EXISTS mail_prospects (
    id BIGINT PRIMARY KEY DEFAULT nextval('mail_prospect_seq'),
    prospect_code TEXT NOT NULL UNIQUE,
    company_name TEXT NOT NULL,
    company_key TEXT NOT NULL UNIQUE,
    owner_userid TEXT REFERENCES agent_users(wecom_userid),
    created_by TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    source_id TEXT NOT NULL DEFAULT '',
    source_ref TEXT NOT NULL DEFAULT '',
    import_batch_id TEXT NOT NULL DEFAULT '',
    experiment_batch_id TEXT NOT NULL DEFAULT '',
    score_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    processing_status TEXT NOT NULL DEFAULT '待触达'
        CHECK (processing_status IN ('待触达','待回复','待处理回复','跟进中','已结束')),
    last_reply_at TIMESTAMPTZ,
    last_reply_sender TEXT,
    revision BIGINT NOT NULL DEFAULT 1,
    projection JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS mail_prospects_visible_idx
    ON mail_prospects (created_by, owner_userid, id DESC);
CREATE INDEX IF NOT EXISTS mail_prospects_status_idx
    ON mail_prospects (processing_status, id DESC);

CREATE TABLE IF NOT EXISTS mail_prospect_contacts (
    id BIGSERIAL PRIMARY KEY,
    prospect_id BIGINT NOT NULL REFERENCES mail_prospects(id) ON DELETE CASCADE,
    contact_name TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    verified BOOLEAN NOT NULL DEFAULT FALSE,
    evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS mail_prospect_contacts_email_key
    ON mail_prospect_contacts (prospect_id, email) WHERE email <> '';
CREATE INDEX IF NOT EXISTS mail_prospect_contacts_lookup_idx
    ON mail_prospect_contacts (email) WHERE email <> '';

CREATE TABLE IF NOT EXISTS mail_prospect_previews (
    token_hash TEXT PRIMARY KEY,
    actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
    operation TEXT NOT NULL CHECK (operation IN ('create','append_contact','update')),
    scope_hash TEXT NOT NULL,
    payload JSONB NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending'
        CHECK (state IN ('pending','confirmed','cancelled')),
    result JSONB,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS mail_prospect_previews_actor_idx
    ON mail_prospect_previews (actor_userid, created_at DESC);

CREATE TABLE IF NOT EXISTS mail_prospect_events (
    id BIGSERIAL PRIMARY KEY,
    prospect_id BIGINT NOT NULL REFERENCES mail_prospects(id) ON DELETE CASCADE,
    actor_userid TEXT NOT NULL,
    action TEXT NOT NULL,
    detail JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS mail_prospect_events_prospect_idx
    ON mail_prospect_events (prospect_id, id DESC);

-- 待触达记录与实际往来邮件的权威关联；一行邮件最多归属一个待触达对象。
CREATE TABLE IF NOT EXISTS mail_prospect_links (
    interaction_id BIGINT PRIMARY KEY REFERENCES customer_email_interactions(id),
    prospect_id BIGINT REFERENCES mail_prospects(id),
    state TEXT NOT NULL CHECK (state IN ('linked','needs_review')),
    candidate_ids BIGINT[] NOT NULL DEFAULT '{}',
    evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    linked_by TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS mail_prospect_links_prospect_idx
    ON mail_prospect_links (prospect_id, state);

-- 共享邮箱下同一收件人可能属于不同销售；跟进进度必须按身份隔离，避免互相误关闭。
DO $$
DECLARE pk_name TEXT;
BEGIN
    IF to_regclass('mail_followups') IS NOT NULL THEN
        SELECT conname INTO pk_name FROM pg_constraint
        WHERE conrelid = 'mail_followups'::regclass AND contype = 'p';
        IF pk_name IS NOT NULL THEN
            EXECUTE format('ALTER TABLE mail_followups DROP CONSTRAINT %I', pk_name);
        END IF;
        ALTER TABLE mail_followups
            ADD CONSTRAINT mail_followups_pkey PRIMARY KEY (actor_userid, mailbox, recipient_email);
    END IF;
END $$;

COMMIT;
