# Utide CRM Tools

0.1.8 adds the bounded overseas company research actions `batch_start` and `batch_status` to `utide_agent_command`. Batch research uses the backend-controlled GlobalBasic/conditional GlobalAdvanced sequence and exposes only owner-scoped status/evidence. The matching backend release and explicit database migration are required; see `docs/mail-overseas-research-deployment-20261026.md` in the repository. The tool does not perform CRM writes, generate drafts, or send email during research.

0.1.4 adds `accountRoutes`, selected only from trusted WeCom account context, with separate agent IDs, API origins and key paths. Legacy single-default configuration remains supported. It retains `lead_action`, `business_lead` and XLSX `mail_batch_action` from 0.1.3. Backends need the matching schema (test 018/019 or reviewed production 020). Upgrade the XLSX channel adapter together; see the dual-account release README or source `docs/mail-dual-openclaw.md`. This update does not activate a production bot or change a database.

Six identity-bound CRM tools for OpenClaw 2026.9.5. Development and peer dependencies are pinned to that version. Use Node `>=24.16.0 <25 || >=26.1.0`.

This plugin needs a separate CRM API and a compatible WeCom channel. It does not connect directly to WeCom SmartSheet. Configure `plugins.entries.utide-crm-tools.config` with `apiOrigin` (HTTP(S) origin, default loopback port 8000) and the required absolute `bridgeKeyPath`. Mount the shared signing key read-only and configure the backend's trusted private network as described in [deployment notes](DEPLOYMENT-NOTES.zh-CN.md).

## Build

```bash
npm ci --ignore-scripts
npm run plugin:build
npm run plugin:validate
npm test
```

Build in an isolated development environment. Local upstream-package tests do not prove compatibility with the server's `@qingchencloud/openclaw-zh` package or its channel plugins. Do not install another OpenClaw runtime into the running server container just to satisfy a peer dependency; verify the image's plugin SDK resolution first.
