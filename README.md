# Utide CRM

面向销售团队的企业微信 AI 业务助手：后端提供客户、联系人、市场情报与邮箱能力，OpenClaw 智能体以受控工具的形式在企业微信私聊中调用这些能力。

机器人只生成建议和草稿，**不自动发送邮件**；所有写入型操作都要经过身份校验与本人确认。

## 架构

```
企业微信用户（私聊）
      │
      ▼
OpenClaw 智能体（wecom-crm / wecom-crm-production）
      │  只能调用插件声明的 utide_* 工具，无法访问数据库或 Shell
      ▼
utide-crm-tools 插件（Node）
      │  用 bridge.key 对请求签名，注入可信发送人身份
      ▼
FastAPI 后端 app/
      ├── 客户 / 联系人 / AI 客户池 / 情报检索
      ├── 销售录入（客户、联系人、销售活动、商机）
      ├── 邮箱试点（草稿生成、保存、同步，IMAP）
      └── 线索管理、公司背景调查、批量邮件
      │
      ▼
PostgreSQL
```

设计原则：

- **身份不由模型决定**。发送人身份取自通道运行时的 `toolContext`，模型无法通过参数指定 actor、owner 或授权。
- **失败即停**。草稿版本冲突、合并冲突、确认过期都会中止写入，不做"猜一个结果继续"。
- **写操作分阶段**。生成 → 展示完整正文 → 本人确认 → 保存，任何一步都不合并。

## 仓库结构

按业务归属：`mail` 管邮箱、收发与草稿，`crm` 管客户、联系人、商机与销售活动；打分、公司查找、联系人查找分别作为原子能力。当前路径、依赖和正式/本地状态见 [模块架构](docs/module-architecture.md)。联系人查找目前位于 `lead_scoring/`，不代表它属于评分业务；目录尚未迁移。

| 路径 | 说明 |
| --- | --- |
| `app/` | FastAPI 后端：路由、权限、邮箱、线索、情报、公司调查 |
| `utide-crm-tools/` | OpenClaw 工具插件（TypeScript），声明受控的 `utide_*` 工具 |
| `modules/wecom_entry/` | 企微入口模块（欢迎语、配对提示、请求分流） |
| `scripts/` | 运维入口、数据回填与发布打包脚本 |
| `tests/` | pytest 用例 |
| `sql/` | 数据库结构与迁移 |
| `dev/` | 本地开发数据库与独立开发环境 |
| `deploy/` | 部署补充文件 |
| `openclaw-handoff/` | OpenClaw 配置片段与交接材料 |
| `docs/` | 项目文档，见 [docs/README.md](docs/README.md) |

## 快速开始（本地开发）

要求：Python 3.12、Node 22、PostgreSQL 16。

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt -r requirements-dev.txt

copy .env.example .env          # 填写数据库与通道凭据
python scripts/check_dev.py     # 统一检查：编译、单元测试
PYTHONPATH=. python run_dev.py  # 启动 API 与调度器
```

启动后，`http://127.0.0.1:8000/agent` 只显示入口提示，业务操作在企业微信私聊中完成。

仅启动 API（不启动调度器）：

```bash
python -m uvicorn app.api:app --host 127.0.0.1 --port 8000
```

运行 CRM 同步：

```bash
python run_sync.py
```

OpenClaw 插件单独构建：

```bash
cd utide-crm-tools
npm install
npm run build     # 输出到 dist/，打包与部署使用该产物
npm test
```

停止本地服务：

```bash
PYTHONPATH=. python stop_dev.py
```

## 核心数据表

| 表 | 内容 |
| --- | --- |
| `customers`、`contacts` | 客户与联系人主数据 |
| `opportunities`、`sales_activities` | 商机与销售活动 |
| `customer_email_interactions` | 实际收发的邮件正文与元数据 |
| `mail_pilot_actions`、`mail_pilot_sync` | 邮件草稿提案与同步断点 |
| `agent_users`、`user_resource_permissions` | 智能体身份与资源权限 |

## 配置

配置全部通过环境变量注入，模板见：

| 文件 | 用途 |
| --- | --- |
| `.env.example` | 本地开发通用变量 |
| `.env.mail-test.example` | 测试环境邮箱实例 |
| `.env.mail-production.example` | 正式环境邮箱实例 |
| `dev/` | 独立开发库与初始化 SQL |

必填项集中在三块：PostgreSQL 连接、企业微信机器人凭据、模型供应商 API Key。**不要把真实密钥写入仓库**：`.env`、`.private/`、`dev/bridge.key` 已在 `.gitignore` 中排除。

## 接口

对外只有三类入口：

| 入口 | 协议 | 文档 |
| --- | --- | --- |
| 模型工具 | 插件声明的 `utide_*` 工具 | [接口参考 §3](docs/api-reference.md) |
| HTTP API | FastAPI，仅接受可信通道签名请求 | [接口参考 §4–5](docs/api-reference.md) |
| 命令网关 | `POST /api/agent/chat`，四类 action | [接口参考 §6](docs/api-reference.md) |

`/api/` 下的所有请求都必须带 `x-utide-actor` / `x-utide-timestamp` / `x-utide-nonce` / `x-utide-signature`，并使用 bridge key 做 HMAC-SHA256 签名；来源 IP 必须在 `UTIDE_TRUSTED_BRIDGE_NETWORKS` 白名单内。详见 [接口参考](docs/api-reference.md)。

## 部署

仓库提供按环境拆分的 Compose 文件。本地开发：

```bash
docker compose -f compose.dev.yml up -d
```

测试与正式环境的镜像、卷、网络与发布流程由目标环境配置维护，不在仓库内保存真实 env。环境拓扑、人员开通与排障见[项目交接与运维手册](docs/project-handover.md)。

## 测试

```bash
python scripts/check_dev.py          # 全部检查
pytest tests                         # 后端用例
cd utide-crm-tools && npm test       # 插件用例
```

## 安全边界

- 客户与邮箱数据仅允许企业微信私聊访问，群聊请求直接拒绝
- 身份与归属字段在插件端和后端双层拒绝，无法通过工具参数伪造
- 请求带时间窗与一次性 nonce，重放会被数据库唯一约束拦截
- 审计只记录身份、路由与结果，不记录聊天正文、邮件内容或凭据
- 机器人不具备数据库直连与 Shell 执行能力

## 分支与合并

不在 `main` 上直接开发，使用 `feature/*`、`fix/*`、`refactor/*`、`chore/*` 分支；改动通过 Pull Request 合入 `main`。

## 文档

完整导航见 [docs/README.md](docs/README.md)。建议按顺序阅读：

1. [项目交接与运维手册](docs/project-handover.md)
2. [代码运行与 OpenClaw 调用详解](docs/代码运行与OpenClaw调用详解.md)
3. [接口参考](docs/api-reference.md)
4. [开发环境与协作](docs/development.md)
