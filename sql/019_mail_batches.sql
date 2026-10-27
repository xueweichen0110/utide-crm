-- Explicit test upgrade after 018. No grants, production initialization or automatic startup DDL.
DO $$ BEGIN
 IF current_database() !~ '_(test|dev)$' THEN RAISE EXCEPTION 'Requires *_test/*_dev database'; END IF;
END $$;
CREATE TABLE mail_batches (
 id UUID PRIMARY KEY, actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
 mailbox TEXT NOT NULL, filename TEXT NOT NULL, sheet TEXT NOT NULL, file_hash TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'preview' CHECK(state IN ('preview','generating','ready','review','saving','done')),
 confirmation TEXT UNIQUE, expires_at TIMESTAMPTZ, snapshot JSONB, binding_hash TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 UNIQUE(actor_userid,mailbox,file_hash,sheet)
);
CREATE INDEX mail_batches_owner ON mail_batches(actor_userid,mailbox,created_at);
CREATE TABLE mail_batch_items (
 id BIGSERIAL PRIMARY KEY, batch_id UUID NOT NULL REFERENCES mail_batches(id),
 row_number INTEGER NOT NULL, input JSONB NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('ready','invalid','duplicate','needs_review','generating','suggested','excluded','skipped','failed','saving','draft_created','outcome_unknown')),
 error TEXT NOT NULL DEFAULT '', target_id BIGINT REFERENCES leads(id),
 subject TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '', facts_version TEXT NOT NULL DEFAULT '',
 version INTEGER NOT NULL DEFAULT 1, action_id UUID REFERENCES mail_pilot_actions(id),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), UNIQUE(batch_id,row_number)
);
