# Utide CRM Tools 服务器交付说明

0.1.4 新增按可信 WeCom 渠道账号选择后端的 accountRoutes，保留单 default 账号旧配置兼容。正式与测试使用不同 Agent、origin 和密钥路径；未知账号、Agent 或私聊会话不匹配直接拒绝，失败不回退到另一后端。XLSX 渠道辅助程序必须同步更新，不能只更新聊天工具。完整部署与回退步骤见双机器人更新包 README（源码 docs/mail-dual-openclaw.md）。

目标版本为 OpenClaw 2026.9.5，开发依赖与 peer 已固定。六工具保留原有身份和业务边界；插件地址与签名密钥路径改由插件配置提供。官方包下的本地测试不等于服务器中文镜像已完成加载验证。

服务器基线：容器 openclaw_20260312，镜像 ghcr.io/1186258278/openclaw-zh:latest，CLI 2026.9.5 (ec9c1a1)，发行包 @qingchencloud/openclaw-zh。已提供的插件列表未见企微通道或本插件；实际 CRM 为企微智能表格，其与 PostgreSQL 的数据关系待查。

## 配置与挂载

在目标配置的 `plugins.entries.utide-crm-tools.config` 中合并以下字段；不要整份覆盖服务器配置：

```json
{
  "apiOrigin": "http://api:8000",
  "bridgeKeyPath": "/run/secrets/utide-bridge.key"
}
```

`apiOrigin` 为 HTTP(S) origin，不带用户密码、路径、查询或 fragment；省略时为 http://127.0.0.1:8000。Docker 中 loopback 指向 OpenClaw 容器自身；示例 api 主机名仅在与后端共享且可解析的网络中有效。实际地址须按部署拓扑确定。请求禁止跟随重定向。

`bridgeKeyPath` 必填且为容器内绝对路径。只读挂载与后端一致的桥接签名密钥；空密钥被拒绝。该文件不是模型 API Key，也不包含在交付包中。配置由部署人员设置，不能由模型工具参数覆盖。

后端设置 `UTIDE_BRIDGE_KEY_PATH` 和 `UTIDE_TRUSTED_BRIDGE_NETWORKS`，按真实桥接容器地址或专用私网子网配置；默认仅信任回环。后端以实际连接 IP 校验来源，继续校验签名、发送人、有效期、nonce 和资源归属。

## 身份与安装边界

- 工具要求 agentId=wecom-crm、messageChannel=wecom、可信私聊发送人及匹配的 sessionKey；account 存在时必须为 default。普通网页聊天不能作为成功调用验证场景。真实企微通道注入的字段尚待核验。
- 本插件依赖独立 CRM API，不直接读写企微智能表格；不包含企微接入通道。
- Node 要求 `>=24.16.0 <25 || >=26.1.0`，开发环境统一 24.19.0。服务器中文镜像须验证 SDK 解析和插件加载，不额外安装第二套 OpenClaw 绕过 peer 问题。
- 修改 src 后按 README 重建 dist 和 openclaw.plugin.json；不要单独修改构建产物。configSchema 由源码生成，包含上述两个字段。
- 交接模板中的额外工具和共享上下文设置仍需逐项核对，不整份覆盖真实配置。

## 验收顺序

2026-10-17联调排障：若插件统一提示拒绝且API无业务请求，先检查OpenClaw容器到API的health、插件apiOrigin/keyPath及密钥可读性。新增安全诊断：catch只输出stage(identity/parameters/configuration/key/transport/response)及五个身份校验布尔值，不输出实际UserID、会话、参数、路径、异常正文或密钥；鉴权规则保持不变。更新服务器实际安装位置的dist/index.js并重新加载插件后，重试一次状态查询，查看docker logs --since 2m openclaw_20260312 2>&1 | grep -F '[utide-crm-tools] failure'。本地TypeScript编译及22项插件测试通过；实际企微上下文字段仍待日志确认，不得仅因猜测session格式而放宽鉴权。

1. 在隔离环境运行统一检查和 PostgreSQL 集成测试，参见仓库 docs/development.md。
2. 备份现有插件及配置，核对实际镜像 digest、网络与挂载后验证目标镜像加载。
3. 两个授权企微测试账号分别查询自己的合成客户，确认跨客户访问、群聊、伪造身份与重放失败。
4. 写入和草稿能力使用测试数据、测试邮箱验证；持久化确认与幂等现已有代码和离线测试，真实数据库/IMAP及双用户链路仍须验收，不能据编译成功认定业务闭环可上线。邮箱部署步骤见仓库docs/mail-pilot.md。

node_modules、日志、Git 元数据与真实密钥不属于交付包。进度和验证证据见仓库 docs/openclaw-alignment-audit.md。
