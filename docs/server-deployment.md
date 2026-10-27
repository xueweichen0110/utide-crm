# 服务器联调与环境变量

> 2026-10-26已合并：日常阅读改用[Docker镜像开发与部署入门指南.md](Docker镜像开发与部署入门指南.md)、[双环境邮件发布固定流程.md](双环境邮件发布固定流程.md)。本文件因历史打包/测试依赖保留原路径，下方原文为版本记录，旧状态和命令不作为当前操作依据。

当前结论：可准备隔离联调，尚未达到正式业务上线条件。本机已验证 Python/Node 单测、插件编译和元数据；邮箱持久化确认、防重复及聊天改稿已有实现和离线测试。Docker 镜像启动、真实 PostgreSQL 表结构、中文 OpenClaw 插件加载及企微双用户调用仍未验证，不能将代码实现等同上线验收。

## 先选择联调范围

新工程师先运行 [开发环境](development.md) 的 compose.dev.yml，使用合成数据。服务器复用现有 pg_container 前，先确认库名、表结构、权限及智能表格与数据库的数据关系。不要运行 dev/init.sql 或批量执行历史 sql/ 文件修改现网库。当前根目录 init.sql 也不能建立完整业务库。

本阶段只部署 API 做受控联调，不启动 scheduler、wecom-bot、mail-setup。API 本身包含写入接口；测试账号应先只授予查询权限。OpenClaw 的真实通道与业务工具仍需另行安装/加载验证。

## .env 需要填写或核对的项目

仓库本地当前没有真实 .env，只维护 .env.example。以下是要求，不代表已检查服务器上的实际配置。保留服务器已有值，逐项合并模板，不覆盖原文件。

| 字段 | 联调时如何设置 |
|---|---|
| DB_NAME / DB_USER / DB_PASSWORD | 所选联调数据库的真实库名、账号和密码；不能从容器名推断 |
| DB_HOST | 原生 Python 进程使用；Docker 外部库模式由 DOCKER_DB_HOST 覆盖 |
| DOCKER_DB_HOST | API 与 pg_container 同属可解析的用户自定义网络时可填 pg_container；其他拓扑填实际可达地址 |
| DB_PORT | 通常 5432；共享网络时填 PostgreSQL 容器内监听端口 |
| DB_CONNECT_TIMEOUT | 默认 3 秒 |
| CRM_DOCKER_NETWORK | 已存在的用户自定义网络名称；仅 server-network 覆盖文件读取 |
| CRM_API_PORT | 建议联调先用 18000，映射到服务器 127.0.0.1；确认端口空闲 |
| UTIDE_TRUSTED_BRIDGE_NETWORKS | 实际 OpenClaw/签名 bot 的私网地址 CIDR，或专用窄子网；保留 127.0.0.1/32,::1/128。默认回环不会放行其他容器 |
| UTIDE_API_ORIGIN | 原生进程使用；当前 Compose 固定为 http://api:8000 |
| LOCAL_AGENT_API_URL | 独立 bot 使用；当前 Compose 固定为 http://api:8000/api/agent/chat |
| UTIDE_BRIDGE_KEY_PATH | 原生进程使用；当前 Compose 固定为 /app/.private/access_control/bridge.key，对应宿主机 .private/access_control/bridge.key |
| PYTHON_EXECUTABLE | 当前 Compose 固定为 /usr/local/bin/python；原生进程按实际解释器路径配置 |

**Compose 中显式 environment 优先于 env_file。** 因此只修改 .env 中的 origin/key/agent URL 不会覆盖上述容器固定值；改拓扑时需同步调整 Compose 和 OpenClaw 插件配置。外部库模式以 DB_* 为准，POSTGRES_DB/USER/PASSWORD 无需填充；不要沿用与目标库不一致的旧 POSTGRES_* 值。

按需启用的功能：

| 功能 | 所需配置与边界 |
|---|---|
| 独立企微 bot | WECOM_AI_BOT_ID / WECOM_AI_BOT_SECRET；仅运行 wecom-bot.mjs 时需要。不能与 OpenClaw 同一账号重复接收 |
| 后端线索筛选 | KIMI_API_KEY / KIMI_BASE_URL / LEAD_SCREENING_MODEL；使用实际供应商地址和可用模型 ID。这组值与 OpenClaw 的模型配置独立 |
| 联网搜索 | ALIYUN_SEARCH_API_KEY；ENDPOINT / ENGINE 默认值已在模板中列出；OPENFDA_API_KEY 按需设置 |
| 表格同步 | 对应 WECOM_*_WEBHOOK_URL、企业凭据、DOC_ID、SHEET_ID 和 FIELD_ID。逐表核对，模板中的历史字段 ID 不一定适用于现有表格 |
| 邮件草稿 | WECOM_MAIL_*、实际草稿箱名称和各人独立授权；只有 .env 配置仍不足，还要有后端用户/邮箱资源权限 |
| 邮箱自助配置页 | MAIL_SETUP_PUBLIC_URL 必须是专门代理 8011 的 HTTPS 地址；服务未启用时可留空 |
| 调度器 | SCHEDULER_TIMEZONE、CRM_SYNC_INTERVAL_SECONDS、MARKET_INTELLIGENCE_HOURS、WECOM_EMAIL_MONITOR_INTERVAL_MINUTES；只在确认同步方向及唯一调度实例后启动 |

两人邮箱试验现支持UTIDE_MAIL_ACCOUNTS_JSON员工邮箱映射和UTIDE_MAIL_PILOT_USERS白名单；仍需真实企微用户、客户归属及个人邮箱资源授权，不能仅添加环境变量即视为开通。约10人的正式规模仍需后续隔离评估和验收。WECOM_MAIL_NAMED_ACCOUNT是用户邮件子进程内部标识，不作为全局.env配置。完整配置见 [邮箱试验说明](mail-pilot.md)。

## 网络与签名密钥

先由服务器维护者只读检查网络；以下命令只输出网络名或子网，不输出凭据：

```sh
docker inspect --format '{{range $name, $network := .NetworkSettings.Networks}}{{println $name}}{{end}}' openclaw_20260312
docker inspect --format '{{range $name, $network := .NetworkSettings.Networks}}{{println $name}}{{end}}' pg_container
docker network inspect --format '{{range .IPAM.Config}}{{println .Subnet}}{{end}}' NETWORK_NAME
```

将 NETWORK_NAME 替换为查到的网络。若两者没有共享的用户自定义网络，需先由维护者确定并配置网络；本覆盖文件只引用已有网络，不会自动连接其他容器。确认共享网络中 `api` 别名未被其他服务占用。设置 CRM_DOCKER_NETWORK 和准确的可信 CIDR，不能用 0.0.0.0/0，也不使用公网地址充当可信桥接来源。

API 与 OpenClaw 使用同一份高强度随机桥接密钥文件。若已有密钥，核对挂载并保留；若没有，由维护者在服务器创建并限制读取权限。不要使用 dev/bridge.key，不将密钥值写入 .env 或聊天。后端宿主机文件为 .private/access_control/bridge.key；OpenClaw 将同一文件只读挂载到 /run/secrets/utide-bridge.key。

在 OpenClaw 的 `plugins.entries["utide-crm-tools"].config` 中合并：

```json
{
  "apiOrigin": "http://api:8000",
  "bridgeKeyPath": "/run/secrets/utide-bridge.key"
}
```

这是 OpenClaw 的配置，不能用后端 .env 替代。上例要求两者共享网络；不适用时改成经过验证的可达 API origin。服务器 OpenClaw 继续保留 2026.9.5；插件详细验收见 [交付说明](../utide-crm-tools/DEPLOYMENT-NOTES.zh-CN.md)。

## 条件满足后的联调命令

在服务器项目目录保存已核对的 .env、密钥及配置，并确认测试库就绪后执行。命令只启动 API，外部数据库不会由这组命令创建或初始化。

```sh
docker compose -f docker-compose.yml -f docker-compose.external-db.yml -f docker-compose.server-network.yml config --quiet
docker compose -f docker-compose.yml -f docker-compose.external-db.yml -f docker-compose.server-network.yml build api
docker compose -f docker-compose.yml -f docker-compose.external-db.yml -f docker-compose.server-network.yml up -d --no-deps api
docker compose -f docker-compose.yml -f docker-compose.external-db.yml -f docker-compose.server-network.yml exec -T api python scripts/docker_healthcheck.py
```

不要回传展开的 compose config 或完整 .env；它们可能包含凭据。健康检查只证明 HTTP 和数据库 SELECT 1 成功，之后仍要完成业务表列核验、插件加载、两个授权私聊用户的查询与隔离测试。

正式上线还需：确认表格/PG数据方向；在真实数据库与测试邮箱验收已实现的持久化确认、幂等和重启恢复；记录可回退的代码/镜像/配置版本。邮箱阶段另需受控启用mail-setup与单一同步任务，见邮箱试验说明。测试前保存现有部署信息，不能把上述联调命令当作已完成上线验收。
