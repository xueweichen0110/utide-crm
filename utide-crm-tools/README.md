# Utide CRM Tools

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
