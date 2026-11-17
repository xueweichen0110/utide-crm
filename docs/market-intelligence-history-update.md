# 历史待处理清单兼容更新（2026-10-19）

目的：保留审计中的 1040 条重复候选和 2399 条未匹配日志，允许新数据链路继续。没有删除、补编号、导入或数据库迁移。

## 边界

- 清单存放 `/app/logs/intelligence-history.json`，由已有 logs 挂载持久保存，绑定当前运行记录文档/子表。
- 仅源报告中明确登记的 record_id 可以暂缓。启动检查仍读取全表；登记行若产品、来源、开始或完成时间改变，拒绝暂缓；未登记空编号行仍阻断。
- 非空业务编号的重复、数据库关联冲突仍检查，不因登记而忽略。市场情报表没有任何历史豁免。
- 新未关联运行若产品、来源及北京时间开始秒与清单重合，则失败并留待人工核对，不自动新增。完成状态变化不允许绕过这个检查。
- 已关联行仍更新原行；新运行使用不同的实际开始时间，可走原有编号、创建意图和回读流程。
- 未启用清单时维持原严格行为；同一进程启用后若文件消失则停止创建，重启仍需完整preflight；文件损坏、文档不符或内容异常时停止。另一台机器的采集/同步必须继续停用。
- 历史数据依然保留，不代表完成去重或入库。清单不是通用的关闭查重开关。未知管理员/人工并发修改无法跨系统锁住，因此要求单一写入程序。

## 更新原 1017 部署目录

上传 `market-intelligence-history-fix-20261019.tar.gz`，在包含 compose.yaml、.env 的目录执行：

```bash
docker compose stop crm-sync
tar -czf "history-fix-backup-$(date +%Y%m%d-%H%M%S).tar.gz" app/intelligence
tar -xzf market-intelligence-history-fix-20261019.tar.gz --strip-components=1
docker compose build --pull=false
```

不覆盖 .env、Compose、字段映射、Dockerfile、logs 或 audit-output。不要挂载旧 cli_reader.cursor-fix.py。无需 migrate、重新授权或重复回填。

离线测试，不请求企业微信：

```bash
docker compose run --rm --no-deps crm-sync python -m unittest discover -s tests -p test_intelligence_history_registry.py -v
```

## 从已经审阅的报告登记（不请求企业微信，不写数据库/CRM）

```bash
docker compose run --rm --no-deps \
  -v "$PWD/audit-output:/audit-output:ro" \
  crm-sync python -m scripts.register_intelligence_history \
  --report /audit-output/runs-audit-20261019-124355-475359.json \
  --expected-count 3439 \
  --expected-sha256 f51a47f1ee609cb582000c369e78620269780d0e4bfe5c54d7e20fbfbc948e08
```

应输出 registered、count=3439，或重复执行输出 already_registered。若报告摘要、数量不同或原清单不一致，脚本中止，不自动扩大豁免。

## 联网验收，按顺序执行

```bash
docker compose run --rm --no-deps crm-sync python -m app.intelligence.runtime preflight --crm
```

运行记录结果应显示 historical_rows_deferred=3439（若历史行已删除/关联会减少），两表 query=ok。若有新未登记行，应调查写入来源，不自动重新审计并扩充清单。

检查通过后先单次执行采集（会写数据库），再小批同步（会写CRM）：

```bash
docker compose run --rm --no-deps collector python -m app.intelligence.runtime collect-once
docker compose run --rm --no-deps -e CRM_SYNC_BATCH_SIZE=1 crm-sync python -m app.intelligence.runtime sync-once
docker compose run --rm --no-deps -e CRM_SYNC_BATCH_SIZE=1 crm-sync python -m app.intelligence.runtime sync-once
```

第二次同步可能处理下一条待同步记录，不是幂等性证明；需结合数据库关联、CRM行ID及单条内容读回验收。若触及850005遵守冷却，不反复重跑。

本地测试替代不了真实接口验收。确认后再启动：

```bash
docker compose up -d collector crm-sync
docker compose logs --tail=100 collector crm-sync
```

旧 cron 保持注释。恢复正式服务前不要删除 logs 中的历史清单。回退代码时旧版 preflight 会重新拦截历史行，数据库/CRM数据不因回退改变。
