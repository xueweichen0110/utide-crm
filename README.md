# Utide CRM

## Mac 本地销售情报智能体 MVP

本地智能体复用现有 PostgreSQL、企微智能表、AI 筛选和企微邮箱能力。
它提供中文对话界面，并遵循以下安全规则：

- 查询、客户列表和统计可以直接执行。
- AI 筛选、创建企微邮箱草稿和回复监控需要二次确认。
- 邮件草稿只允许 S/A/B 客户，且会排除企微客户表中已有客户。
- MVP 不自动发送邮件；最终发送必须在企微邮箱中人工确认。

启动：

```bash
PYTHONPATH=. .venv/bin/python run_dev.py
```

然后在 Mac 浏览器访问：

```text
http://127.0.0.1:8000/agent
```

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
IP、回调域名或云服务器。Mac 在线时，同事可以在企微中私聊机器人，或在群
聊中 @机器人。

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

机器人支持与本地网页相同的中文指令。筛选、邮箱监控和创建草稿会要求回复
“确认”；自动发送邮件仍被禁止。

邮箱回复监控由本地 `scheduler_service.py` 每小时执行一次。只有发现新发送、
新回复、回复率变化或监控失败时，企微机器人会主动通知所有启用的管理员。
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
状态，才能访问 CRM 功能。任何成员都可以发送 `我的userid` 查看自己的企微
userid。所有企微命令写入 `agent_audit_log`，便于审计。

运行智能体单元测试：

```bash
PYTHONPATH=. .venv/bin/python scripts/test_local_agent.py
```
