-- Public company research has its own owner scope; no mailbox or CRM prerequisite.
CREATE TABLE company_research_jobs (
 id UUID PRIMARY KEY,
 actor_userid TEXT NOT NULL REFERENCES agent_users(wecom_userid),
 request_key TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('queued','running','completed','partial','failed')),
 items JSONB NOT NULL CHECK(jsonb_typeof(items)='array'),
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 completed_at TIMESTAMPTZ,
 UNIQUE(actor_userid,request_key)
);
CREATE INDEX company_research_jobs_retention ON company_research_jobs(state,completed_at);
