# Utide CRM

## 当前入口与整理工作

两人共同开发请先使用 [共同开发环境](docs/development.md)：独立开发数据库、合成客户和统一检查命令，默认只运行 API 与数据库。

两名销售共用 OpenClaw 的邮箱试验见 [邮箱试验说明](docs/mail-pilot.md)：聊天生成/修改草稿、本人确认后保存邮箱、人工发送后同步实际正文；功能默认关闭。此流程使用持久化确认和独立同步入口，下方旧脚本规则不作为试验接口的验收依据。

后续代码整理和 OpenClaw 2026.9.5 对齐以 [codex.md](codex.md) 为工作依据，已核实的调用链与待处理项见 [对齐盘点](docs/openclaw-alignment-audit.md)。服务器 OpenClaw 使用 Docker，CLI 已确认版本 2026.9.5；用户提供的插件列表未见企微通道及本项目业务插件。实际使用的 CRM 是企微智能表格，与 PostgreSQL 的连接和仓库后端部署情况仍需核验。

销售业务当前通过授权企业微信私聊使用。`/agent` 已停用原网页聊天，只显示转向企微的提示；客户与邮箱数据接口不接受群聊请求。OpenClaw 六工具与独立企微机器人都是现有接入代码，切换前需核对文件上传、通知投递和确认流程，避免同一机器人账号重复接收。

## 本地销售情报智能体

本地智能体复用现有 PostgreSQL、企微智能表、AI 筛选和企微邮箱能力。
它通过企微处理中文业务指令，并遵循以下规则：

- 查询、客户列表和统计需具备对应资源权限；全局统计要求全范围权限。
- AI 筛选、创建企微邮箱草稿和回复监控需要二次确认。
- 邮件草稿只允许 S/A/B 客户，且会排除企微客户表中已有客户。
- MVP 不自动发送邮件；最终发送必须在企微邮箱中人工确认。

以下是已有本机开发模式，Python 路径为 macOS/Linux 示例；它会启动 API、调度器，并在配置机器人凭据时启动独立 bot。调度器会触发真实同步、情报采集及邮箱监控，须先确认环境和唯一运行实例。Docker 部署见 [运行说明](docs/docker.md)。

启动：

```bash
PYTHONPATH=. .venv/bin/python run_dev.py
```

启动后在企微中私聊已配置的机器人；`http://127.0.0.1:8000/agent` 仅提供入口提示。

停止：

```bash
PYTHONPATH=. .venv/bin/python stop_dev.py
```

可用指令示例：

- `查看仪表盘和回复率`
- `列出前 10 家优先客户`
- `筛选 10 家高优先级市场情报`
- `为 Hudson Biotech 撰写邮件草稿`
- `监控企微邮箱回复`
- `搜索 Hudson Biotech 的联系人和邮箱`
- `搜索 Tirzepatide 最新市场情报`

## 阿里云联网搜索

机器人使用阿里云 IQS 联网搜索作为中国大陆可访问的公开网页检索入口。
在阿里云信息查询服务中开通 UnifiedSearch 并创建 API Key，然后在 `.env`
中加入：

```text
ALIYUN_SEARCH_API_KEY=你的APIKey
ALIYUN_SEARCH_ENDPOINT=https://cloud-iqs.aliyuncs.com/search/unified
ALIYUN_SEARCH_ENGINE=LiteAdvanced
```

搜索结果会返回来源链接和摘要，不会自动写入 CRM，也不会把网页内容直接当作
已验证联系人。API Key 不要发送到聊天或提交到 Git。

## 接入企业微信智能机器人

该项目使用企业微信智能机器人 API 模式的 WebSocket 长连接，不需要公网
IP 或回调域名。运行主机在线时，已授权同事可以在企微中私聊机器人。
以下步骤用于独立 `wecom-bot.mjs`；使用 OpenClaw 企微通道时，应先核对通道插件配置和账号归属。

1. 在企业微信工作台进入“智能机器人”，创建机器人。
2. 选择“API 模式创建”与“使用长连接”。
3. 获取 Bot ID 和 Secret。Secret 不要发送到聊天或提交到 Git。
4. 在项目 `.env` 中增加：

```text
WECOM_AI_BOT_ID=你的BotID
WECOM_AI_BOT_SECRET=你的Secret
```

5. 安装一次机器人依赖并重启服务：

```bash
npm install
PYTHONPATH=. .venv/bin/python stop_dev.py
PYTHONPATH=. .venv/bin/python run_dev.py
```

机器人支持上述中文指令。筛选、邮箱监控和创建草稿会要求回复
“确认”；自动发送邮件仍被禁止。

邮箱回复监控由本地 `scheduler_service.py` 每小时执行一次。只有发现新发送、
新回复、回复率变化或监控失败时，通知进入队列；投递时再次核对管理员状态与 AI 客户池权限，技术错误只投递给指定维护账号。
无变化时不发送消息。可通过 `.env` 调整周期（最短5分钟）：

```text
WECOM_EMAIL_MONITOR_INTERVAL_MINUTES=60
```

市场情报默认每天北京时间 09:00、12:00 和 21:00 自动采集 ClinicalTrials.gov 与
openFDA 数据，并保存到 PostgreSQL。可以在 `.env` 中调整时区、采集小时和
CRM 同步周期：

```text
SCHEDULER_TIMEZONE=Asia/Shanghai
MARKET_INTELLIGENCE_HOURS=9,12,21
CRM_SYNC_INTERVAL_SECONDS=900
```

修改后需要执行 `stop_dev.py` 再执行 `run_dev.py`。如果电脑在计划时间短暂休眠，
30 分钟内恢复时会补跑一次；同一个市场情报任务不会并发重复运行。手工验证采集
仍可执行 `PYTHONPATH=. .venv/bin/python scripts/run_daily_intelligence.py`，该命令
会写入真实数据库，使用前请确认环境。

企微入口采用默认拒绝权限策略。用户必须存在于 `agent_users` 表且处于启用
状态，并拥有相应资源权限，才能访问 CRM 功能。`我的userid` 当前同样经过身份授权，未授权成员不能借此绕过入口检查。命令类别与结果写入 `agent_audit_log`，请求审计另存身份、路由和结果，不记录原始聊天正文。

运行智能体单元测试：

```bash
PYTHONPATH=. .venv/bin/python scripts/test_local_agent.py
```
