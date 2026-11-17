# 2026-10-17 调用限制修复更新

仅用于市场情报和市场情报运行记录两张表。没有数据库迁移，没有删除或自动清理历史数据。

## 改动

- 正式同步中，已有关联的记录每批最多 100 行，共用一次写前查询和一次写后查询。
- 查询同时检查目标 ID 和业务编号，检测编号被其他行占用；结果达到上限或缺字段时拒绝继续。
- 写后确认包括业务编号唯一性及空字段清除；读回失败整批保持 pending，不当作成功。
- 数据库版本或关联在操作期间变化时拒绝使用旧数据确认成功。
- 未关联行仍走原有逐条创建/查重及持久创建意图流程，未降低防重复要求。
- 正式同步遇到普通批次错误会记录尝试时间并隔离该批，允许另一张表继续；下轮失败成员逐条处理，避免坏链接使正常记录永久饥饿。
- CLI 请求默认间隔 2 秒（同一进程）；批量 webhook 更新默认间隔 2 秒。
- 850005 立即停止本轮，保存冷却到 `/app/logs/cli-cooldown.json`。Compose 的 logs 挂载使冷却跨单次容器及重启保留。
- 默认冷却 3600 秒是本地保护设置，不代表企业微信额度恢复时间；冷却后仍受限会再次暂停。冷却期间不会自动重试 CLI 请求。
- 临时回填一次启动只读取一次游标快照核对精确时间，再按批次共享 SQL 读回。没有候选时不扫描全表。
- 同一批更新不是跨系统事务：网络失败前已完成的远端更新不能回滚，但已有链接仍保留，重新执行更新同一行，不自动新增。

## 现有目录更新（使用补丁 tar 包）

把 `market-intelligence-rate-fix-20261017.tar.gz` 上传到当前部署目录，进入该目录后执行：

```bash
docker compose stop crm-sync
tar -czf "rate-fix-backup-$(date +%Y%m%d-%H%M%S).tar.gz" app/intelligence/cli_reader.py app/intelligence/crm_sync.py
tar -xzf market-intelligence-rate-fix-20261017.tar.gz --strip-components=1
docker compose build --pull=false
```

补丁只更新两份正式 Python 代码、临时回填脚本、测试及本说明，不覆盖 `.env`、字段映射、Dockerfile、Compose、logs 或历史审计报告。不要再挂载旧的 `cli_reader.cursor-fix.py`，它会覆盖镜像里的本次修复。新的代码已经包含之前的游标修复。

本地单元测试（模拟 CLI，不访问企业微信）：

```bash
docker compose run --rm --no-deps crm-sync python -m unittest discover -s tests -p test_intelligence_rate_limit.py -v
```

默认保护参数已写在代码中，旧 `.env` 不需要新增配置。需要调整时可在 `.env` 设置 `WECOM_CLI_MIN_INTERVAL_SECONDS=2`、`WECOM_CLI_COOLDOWN_SECONDS=3600`、`CRM_WRITE_INTERVAL_SECONDS=2`。不要通过删除冷却状态或设置零间隔来反复尝试额度。

## 后续回填（会写入已有行，当前更新阶段先不执行）

接口恢复后，先做一次只读编号查询，确认正常后再执行：

```bash
docker compose run --rm --no-deps crm-sync python -m scripts.backfill_linked_intelligence_runs --apply --limit 100 --batch-size 50
```

该命令只更新已有链接的运行记录，跳过已同步记录；支持 `--limit 5000` 和每批 `--batch-size 1..100`。默认不带 `--apply` 为预览，但预览仍需读取企业微信、会消耗调用额度。每次启动有一次全表游标读取成本，不要反复用极小 limit 重启。

历史未关联日志、重复候选仍未清理；正常 `preflight --crm` 仍会严格检查。不要为绕过历史问题直接启动 `docker compose up -d crm-sync`。

## 本次验证范围

本地运行市场情报相关测试共 72 项，65 项通过，7 项需要专用 PostgreSQL 数据库而跳过。批量 SQL 构造、调用次数、限流持久化、读回失败不标成功、坏批次不阻塞另一张表已通过模拟测试及独立代码审查。未在本机实际构建或运行 Docker，未连接服务器或真实企业微信验证新批量 SQL；首次联网应小批量验证，不承诺不会再次触及平台额度。

## 回退

停止 crm-sync，用上述备份恢复两份 Python 文件后重新构建。已经写入的数据库和智能表格内容不会因代码回退而撤销。旧临时脚本在目录根部可留作归档，正式使用镜像中 `scripts/` 下的新脚本。
