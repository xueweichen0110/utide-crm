# WeCom multi-user isolation

`agent_users` is the existing app-user table. `user_resource_permissions` supplies explicit `(wecom_userid, resource, scope)` grants. Role labels alone never grant API access.

Resources: `crm`, `ai_crm`, `intelligence`, and `mail:<address>`. Scopes: `read_own`, `read_all`, `write_own`, `write_all`, `admin`. Read and write grants are separate; resource admin includes both. Original CRM ownership uses `crm_salesperson_userid`; AI-pool ownership uses `outreach_owner_userid`. Missing mappings, unassigned rows and unknown/disabled identities fail closed. Contact access follows the parent customer. CRM admin does not grant any mailbox access.

Approved administrators: `cxw` (Xuewei), `QiGang`, `WangRenYou`. Named mailboxes remain independently assigned to `QiGang` and `WangRenYou`; Xuewei's existing default mailbox is explicitly granted during local installation. Existing disabled users stay disabled. No real sales identity is invented; use the onboarding command below with verified WeCom and CRM identifiers.

## Trusted transport

The OpenClaw plugin uses `toolContext.requesterSenderId`, preserves WeCom casing, and requires `wecom-crm`, channel `wecom`, account `default` and a matching private session. Identity is never parsed from prompt text or model arguments. Six tools call loopback FastAPI with an HMAC covering method, path/query, body hash, actor, chat type, timestamp and nonce. The backend rejects missing/tampered/expired/replayed credentials, and identity or ownership fields in payloads. Nonces are shared in PostgreSQL across workers. The standalone `wecom-bot.mjs` signs the verified SDK sender in the same way.

The key is `.private/access_control/bridge.key`, readable only by the local service account. It must not be exposed through tools, committed, printed or placed in prompts. Local OS administrators and installed plugin code are trusted; this is not an OS-user sandbox.

OpenClaw keeps a single `wecom-crm` Agent with per-channel-peer sessions, but restricts it to the six authenticated tools. Shell, filesystem, direct database/MCP/WeCom, memory, browser and cross-session tools are excluded. Shared workspace bootstrap and skills are disabled to avoid injecting private shared material. API data and mailbox commands are private-chat-only. The old unauthenticated browser console is retired; it directs users to WeCom.

## Data and audit

Searches filter in SQL before returning rows. CRM intake derives attribution from the trusted user, locks matching customers and checks ownership before any write. Email matching for contacts is limited to the current customer. CRM writes and their success audit share a transaction. Request audit stores identity, route, action, outcome and request ID, never request bodies, message text, mail credentials or transport signatures. Existing `agent_audit_log` is retained and now records command categories rather than raw chat text. Confirmation tokens are user-bound, single-use, expiring, and permissions are rechecked before execution. Mailbox credentials are selected in a separate worker process, without modifying the API process environment.

## Local operator commands

Run in the backend project using its Python environment. These commands are not agent tools.

```sh
.venv/bin/python -m scripts.manage_resource_access onboard-sales --userid EXACT_WECOM_ID --salesperson EXACT_CRM_OWNER_ID --display-name NAME --ai-pool-read
.venv/bin/python -m scripts.manage_resource_access grant --userid EXACT_WECOM_ID --resource ai_crm --scope write_own
.venv/bin/python -m scripts.manage_resource_access revoke --userid EXACT_WECOM_ID --resource ai_crm --scope read_all
```

Onboarding refuses an existing identity, so it cannot silently change a user's role or owner mapping. Grant changes apply on the next request. Mail access additionally requires a separately configured mailbox binding; resource grants do not bind an arbitrary mailbox.

## Tests

```sh
.venv/bin/python -m unittest discover -s tests -p test_resource_permissions.py -v
.venv/bin/python -m unittest discover -s tests -p test_access_api_postgres.py -v
```

PostgreSQL tests create a temporary schema, clone table definitions only, replace sequence defaults with isolated identity sequences, use synthetic rows and drop that schema afterward. No real customer rows, mail sends, mailbox reads, AI requests or sync jobs are used. Plugin tests and compilation run in `utide-crm-tools` via `npm test` and `npm run build`.

Existing mail features remain drafts and monitoring. This authorization change does not add bulk send or unrestricted mailbox browsing. Original CRM intake/search and independently authorized AI-pool operations are supported; aggregate pool reports require all-scope grants. AI `write_own` can review outreach state for owned records. `qigang` can access all CRM customers; pre-existing draft generation still requires a valid eligible screening record.

## Operation and rollback

Apply `sql/015_resource_permissions.sql` once (idempotent), provision the private signing key, install backend and plugin, build/validate the plugin and apply the per-agent tool policy. Refresh running services. Old unsigned tools intentionally receive 401 and cannot be used as a fallback.

Installation backups are kept under `.private/access_control/` on the local project, excluded from Git. Do not restore the old open tool policy while the bot is serving sales users. If rollback is needed, disable the bot first, restore the matching backend/plugin/config together and retain audit tables. No migration drops customer data.
