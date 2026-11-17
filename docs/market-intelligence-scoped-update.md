# 2026-10-20 按采集批次同步更新

## 平台额度的结论

本次检查了官方CLI命令参考及官方仓库问题反馈，没有找到可据此确认当前企业机器人文档读取额度、窗口或恢复时间的公开说明。仓库 issue #152 是用户对额度透明性的反馈，不是平台承诺：https://github.com/WecomTeam/wecom-cli/issues/152 。普通服务端API、群机器人消息频率不能直接套用到CLI/MCP文档读取。

准确额度应向企业微信支持或CLI项目维护者确认：当前机器人/企业/授权用户的限制维度，每分钟/小时/日窗口，批量query如何计费，850005何时恢复，是否提供查询和扩容。可提供版本、错误码、发生时间和hint作排查；不要公开Bot Secret、Token、Webhook或授权文件。本次不发送支持请求、不压测探测额度。

## 新行为

- 采集仍为北京时间9、12、21点。开始前在现有logs目录写入恢复标记，结束后登记本次新增运行记录ID和本次实际变化情报ID。
- 同步进程每分钟只轮询本地批次队列；没有ready批次则返回idle、零CLI读取。采集完成才有新工作，不再每分钟遍历数据库历史积压。
- 启动和普通sync-once只做本地数据库检查，不自动执行全表CRM审计。手动preflight --crm保留，但会消耗读取额度，不要循环调用。
- 默认每批50条：新增行共享一次编号查重，再共享写前和写后查询；已关联行不再逐条查询。约112条全新运行通常分3批，数据查询约9次，另有首次字段校验。实际还取决于变化情报数、异常和版本，不是平台计费次数保证。
- 新增前持久化创建意图；Webhook返回ID立即保存原行关联。超时或读回失败后不再次盲目创建，未知结果必须核对。
- 已成功记录保留在数据库和批次检查点。CLI/查询错误不再把整批当作坏数据逐条重试。触限、读取异常或本地请求预算耗尽都会保存进度、暂停本轮。
- 能确定具体ID的数据冲突会登记到批次blocked清单，不立即展开成逐条查询；其余批次继续，受影响批次的健康成员在下次处理。全部正常成员完成后若仍有阻塞行，phase=blocked，需要人工核对，不能视作整批成功。
- 默认每轮最多16次CLI调用，本地保护预算不是平台额度。默认失败后至少3600秒再尝试，且遵守已有冷却文件；冷却期轮询本地文件，不调用CLI。
- 旧的failed/pending记录与3439条登记历史行均不自动纳入新批次；不删除、不修改其历史处理决定。历史维护仅显式sync-once --backlog，不能作为日常运行命令。
- health=healthy只表示工作进程/心跳活着；业务成功需查看scope结果phase=done、deferred及status队列状态。

## 更新现有1017部署目录

将 market-intelligence-scoped-fix-20261020.tar.gz 上传到现有目录。必须先停止两个服务，避免采集运行中替换代码：

```bash
docker compose stop collector crm-sync
tar -czf "scoped-fix-backup-$(date +%Y%m%d-%H%M%S).tar.gz" app/intelligence
tar -xzf market-intelligence-scoped-fix-20261020.tar.gz --strip-components=1
docker compose build --pull=false crm-sync
```

只构建一个共用镜像，避免之前两个服务并发导出同名镜像的问题。补丁不覆盖.env、字段映射、Dockerfile、Compose、logs或audit-output，不需要数据库迁移、重新登记历史或历史回填。

离线测试（不访问企业微信）：

```bash
docker compose run --rm --no-deps crm-sync python -m unittest discover -s tests -p test_intelligence_scoped_sync.py -v
docker compose run --rm --no-deps crm-sync python -m app.intelligence.runtime sync-once
```

首次升级没有新批次时应显示idle=true、cli_requests=0，即使数据库仍有旧积压。这不是丢数据；旧积压已明确隔离。

不要删除旧冷却文件来绕开850005。等冷却结束，做一次新版采集（会写数据库并建立新批次）：

```bash
docker compose run --rm --no-deps collector python -m app.intelligence.runtime collect-once
docker compose run --rm --no-deps crm-sync python -m app.intelligence.runtime sync-once
docker compose run --rm --no-deps crm-sync python -m app.intelligence.runtime status
```

同步输出phase=done、无failed/deferred后核对新运行的编号和CRM行。不把旧pending总数当作本批失败。若显示deferred，保留输出等待retry_at，不立即重跑、不执行全表扫描诊断。

确认后才启动两个服务：

```bash
docker compose up -d collector crm-sync
docker compose logs --tail=60 collector crm-sync
```

旧cron和另一台机器继续关闭。保留logs/intelligence-history.json、logs/cli-cooldown.json和整个logs/collection-scopes目录。批次文件不能手动扩大ID列表；数据库配置改变时原批次会拒绝运行。

## 可选设置（有代码默认值，旧.env无需修改）

- CRM_SCOPE_BATCH_SIZE=50：每个共享查询批次，1..50。
- CRM_SCOPE_MAX_CLI_REQUESTS=16：每次消费本地调用预算，最低3。
- CRM_SCOPE_RETRY_SECONDS=3600：失败后本地退避，最低300秒；仍服从平台冷却标记。
- WECOM_CLI_MIN_INTERVAL_SECONDS=2、CRM_WRITE_INTERVAL_SECONDS=2：沿用已有节流设置。

## 验证边界

本地98项测试中91项通过，7项专用PostgreSQL集成测试因无测试数据库而跳过；已做独立代码审查和独立部署包提取验证。本地检查不能证明真实平台额度，尚需服务器实际新批次验收。本次没有访问服务器数据库/CRM，没有宣称彻底杜绝850005。目标是显著减少请求，并使再次受限时不丢进度、不重复创建、不放大请求。

## 回退

停止两个服务，恢复备份中的app/intelligence并重建镜像。不要删除任何scope/历史/冷却文件。旧版本不会消费新scope队列，并可能重新处理历史积压，所以回退后保持同步停止，先确定维护方案。
