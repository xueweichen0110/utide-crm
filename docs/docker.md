# Docker 运行说明

镜像包含 Python 和 Node，运行时不依赖宿主机 .venv。密钥通过本地 .env 注入；不要提交该文件。构建上下文排除了 .env、.private、data、logs 和虚拟环境。运行时挂载原 data、logs、.private，保留邮箱配置和队列。

## 当前机器：复用已有数据库

检查发现已有 ai_crm_db，数据卷为 ai_crm_pgdata，5432 已占用。不要直接启动基础 Compose 中的 postgres，也不要删除任何数据卷。保留 .env 中原有 DB_NAME、DB_USER、DB_PASSWORD。Docker Desktop 下 DOCKER_DB_HOST 默认 host.docker.internal；Linux 上应改为容器可访问的数据库地址或配置 host-gateway。

```sh
docker compose -f docker-compose.yml -f docker-compose.external-db.yml build api
docker compose -f docker-compose.yml -f docker-compose.external-db.yml up -d api
docker compose -f docker-compose.yml -f docker-compose.external-db.yml exec -T api python scripts/docker_healthcheck.py
```

若本地 API 仍占用 8000，先设置 CRM_API_PORT=18000 验证。健康检查同时验证 HTTP 和数据库 SELECT 1，不验证完整业务表结构。API 仅映射本机回环地址，保留原身份验证。

停止本地旧 scheduler 和 wecom-bot 后，再启动容器任务，避免重复同步和通知：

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

使用外部数据库时，所有 compose 命令均添加上述两个 -f 参数。交接 JSON 中 MCP 改用 docker compose exec -T api python mcp/crm_server.py；替换 /ABSOLUTE/PATH/utide-crm-poc，并在使用外部数据库时补齐 -f 参数。该模板面向运行在宿主机的 OpenClaw，不是可直接覆盖的真实配置；不要覆盖已有密钥。OpenClaw 本身的容器镜像、插件及私有 workspace 不在此仓库，本次未迁移其运行实例。MCP 的业务鉴权需另外端到端验证。

## 验证记录

静态语法及 Compose 配置验证通过；原 batch_score_leads.py 和 app/collectors/pubmed.py 内容哈希保持不变。镜像构建被 Docker Hub token 服务连接超时阻塞，因此尚未完成新镜像启动及容器内数据库连通性验证。没有启动机器人、定时任务或修改现有数据库。
