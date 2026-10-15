# Docker 运行说明

服务器当前应先按 [服务器联调与环境变量](server-deployment.md) 核对 .env、共享网络、密钥挂载和上线条件；只启用 API 验证，不直接启动整组 workers。

当前对齐状态见 [OpenClaw 盘点](openclaw-alignment-audit.md)。新工程师使用 [共同开发环境](development.md) 的独立 compose.dev.yml。以下为部署方式说明，不代表 OpenClaw 2026.9.5 已完成容器联调。签名传输已支持配置 API 地址、密钥路径及可信私网；workers 启动前仍须配置实际网络。健康检查通过不能证明业务调用成功。

Compose 内部使用 `UTIDE_API_ORIGIN=http://api:8000`；共享密钥路径为 `/app/.private/access_control/bridge.key`。必须把 `UTIDE_TRUSTED_BRIDGE_NETWORKS` 设置为实际桥接容器的私网地址或专用窄子网 CIDR；默认仅信任回环，不会自动信任所有容器。禁止设置公网或全网 CIDR。API 的 uvicorn 使用 `--no-proxy-headers`，以实际连接来源校验，并继续强制 HMAC、发送人、时间戳和 nonce 验证。OpenClaw 容器需加入实际选定网络并只读挂载同一签名密钥，插件配置见其交付说明。

镜像包含 Python 和 Node，运行时不依赖宿主机 .venv。密钥通过本地 .env 注入；不要提交该文件。构建上下文排除了 .env、.private、data、logs 和虚拟环境。运行时挂载原 data、logs、.private，保留邮箱配置和队列。

## 当前机器：复用已有数据库

历史本机部署记录中已有 ai_crm_db，数据卷为 ai_crm_pgdata，5432 已占用；这不是当前服务器的实测结论。2026-10-14 用户提供的服务器容器名为 pg_container，实际数据库和数据卷仍需核实。不要直接启动基础 Compose 中的 postgres，也不要删除任何数据卷。保留 .env 中原有 DB_NAME、DB_USER、DB_PASSWORD。Docker Desktop 下 DOCKER_DB_HOST 默认 host.docker.internal；Linux 上应改为容器可访问的数据库地址或配置 host-gateway。

```sh
docker compose -f docker-compose.yml -f docker-compose.external-db.yml build api
docker compose -f docker-compose.yml -f docker-compose.external-db.yml up -d api
docker compose -f docker-compose.yml -f docker-compose.external-db.yml exec -T api python scripts/docker_healthcheck.py
```

若本地 API 仍占用 8000，先设置 CRM_API_PORT=18000 验证。健康检查同时验证 HTTP 和数据库 SELECT 1，不验证完整业务表结构。API 仅映射本机回环地址，保留原身份验证。

完成上述网络适配，并核实 OpenClaw 通道与独立 bot 的账号归属后，停止旧 scheduler 和 wecom-bot，再启动所需容器任务，避免重复同步和通知：

```sh
docker compose -f docker-compose.yml -f docker-compose.external-db.yml --profile workers up -d api scheduler wecom-bot
```

邮箱配置服务按需使用 --profile mail 启用；继续用专用 HTTPS 入口代理 8011，勿公开 CRM API。

## 新环境使用内置数据库

填写 .env 中 POSTGRES_DB、POSTGRES_USER、POSTGRES_PASSWORD，再运行 docker compose up -d --build api。现有卷必须使用原凭据；修改环境变量不会修改数据库密码。init.sql 仅包含最初 customers 表，不能建立完整业务库。正式运行前需要备份、恢复现有业务数据库，并核对 sql/ 中迁移，不自动执行全部历史 SQL。

## 管理脚本与 OpenClaw

原 .venv/bin/python scripts/manage_resource_access.py 改为：

```sh
docker compose exec -T api python scripts/manage_resource_access.py --help
```

使用外部数据库时，所有 compose 命令均添加上述两个 -f 参数。交接 JSON 的旧 MCP 使用 docker compose exec 调用 mcp/crm_server.py，但该脚本目前没有按 API 要求签名，不能直接用于销售智能体。优先对齐 utide-crm-tools 六工具链路。模板原本面向宿主机 OpenClaw，不能直接覆盖当前服务器 Docker 配置；不要覆盖已有密钥。OpenClaw 实例、企微通道插件及私有 workspace 不在此仓库。

## 验证记录

静态语法及 Compose 配置验证通过；原 batch_score_leads.py 和 app/collectors/pubmed.py 内容哈希保持不变。镜像构建被 Docker Hub token 服务连接超时阻塞，因此尚未完成新镜像启动及容器内数据库连通性验证。没有启动机器人、定时任务或修改现有数据库。
