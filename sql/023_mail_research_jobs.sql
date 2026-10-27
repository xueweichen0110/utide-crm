-- Durable per-batch research progress. Apply explicitly after 019/020; no startup DDL.
CREATE TABLE mail_research_jobs (
 id UUID PRIMARY KEY,
 batch_id UUID NOT NULL UNIQUE REFERENCES mail_batches(id),
 actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
 mailbox TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('queued','running','completed','partial','failed')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 completed_at TIMESTAMPTZ
);
CREATE INDEX mail_research_jobs_owner ON mail_research_jobs(actor_userid,mailbox,created_at);
CREATE TABLE mail_research_job_items (
 job_id UUID NOT NULL REFERENCES mail_research_jobs(id) ON DELETE CASCADE,
 batch_item_id BIGINT NOT NULL REFERENCES mail_batch_items(id),
 state TEXT NOT NULL CHECK(state IN ('queued','running','completed','not_found','skipped','failed')),
 evidence JSONB,
 error TEXT NOT NULL DEFAULT '',
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 PRIMARY KEY(job_id,batch_item_id)
);
CREATE INDEX mail_research_job_items_state ON mail_research_job_items(job_id,state);
