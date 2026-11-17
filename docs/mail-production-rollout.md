# QiGang 邮件模块正式部署与切换方案

2026-10-20。首期范围：XLSX/人工提供联系人 → 本人业务线索 → 邮件建议 → 本人审核 → qigang@utidebio.com 草稿 → 手动发送。暂无正式发布结论。此文件是后续部署交接入口，和线索及批量模块统一交付；不要分别套用多个旧包。

## 已核实的服务器基线

- 正式数据库：pg_container / utide_crm，PostgreSQL16.15，Docker网络 pg-network；现只有 postgres 登录角色。
- OpenClaw：openclaw_20260312，网络 root_default。正式API候选同时接入这两个既有网络。
- 原开发API：18000；nep邮箱联调API：18001，监听及加密私有卷继续保留。
- 正式账号：agent_users 中 QiGang 已启用，crm_salesperson_userid=QiGang。新建本人线索可以使用该身份，不要求把历史客户重新划归QiGang。
- 原正式客户/联系人/活动归属没有匹配启用人员；本轮不批量改归属。正式邮件正文表现为空。
- 正式库缺部分权限、邮件运行状态及业务线索对象。**仅改连接参数或启动容器无法启用本功能。**

## 交付物与尚待完成的发布门槛

已经准备：`compose.mail-production.yml` 候选编排、`.env.mail-production.example` 配置模板、`mail-batch-deploy.md` 批次验收指南、XLSX填写模板、测试库显式018/019迁移、代码与模拟测试。

正式编排只启动API（批次后台在该API中执行），不启动旧scheduler、CRM自动同步或第二个企微bot。18002只绑定服务器回环；OpenClaw通过专用容器别名访问。正式配置、数据库账号、桥接密钥和私有卷独立于测试；nep绑定不复制到QiGang。

**尚缺正式版本化迁移与副本演练、真实PG集成、QiGang真实草稿和附件上传验收。**现有015/016不能直接整段套到正式库，018/019明确只允许_test/_dev，不能通过删除保护或临时改库名绕过。

正式迁移必须根据`mail-production-schema-review.md`编制并复核：补权限/防重放/审计对象；扩展原邮件正文表而非清空；补同步/草稿操作表和视图；新增业务线索及批次表；保留旧筛选外键和历史字段；核对全局Message-ID约束的外部依赖；记录版本、校验值和迁移锁。已有同名异构对象须停止处理，不能用IF NOT EXISTS掩盖。

## 部署顺序

### 1. 冻结一个候选版本，测试环境完成小样本

统一合并线索和批次代码，固定插件/通道补丁/镜像版本及校验清单。保留旧镜像实际ID、配置和私有卷备份。按`mail-batch-deploy.md`在utide_test运行隔离schema测试及真实草稿验收；模板上传、修改、确认、重复确认、部分失败及重启恢复都通过后才能进入正式副本演练。

### 2. 备份正式库并在隔离副本演练

在服务器受限备份目录保存utide_crm逻辑备份、角色定义和现有部署清单，不把备份发到聊天或收入发布包。恢复到独立副本，使用同一候选版本演练正式迁移、最小权限角色、QiGang资源授权、重复迁移和回退。验证原客户/联系人/活动数量、ID和外键保留，迁移异常事务能回滚。不得让副本任务连接正式邮箱或CRM写入端。

### 3. 配置正式数据库角色与最小授权

建立专用应用登录角色，不让正式API继续用postgres；迁移由独立管理员执行。按实际服务SQL授予所需schema、表和序列权限，并明确拒绝不需要的角色管理/建库权限。配置QiGang的本人线索和本人邮箱资源权限；管理员角色本身不能替代资源授权。不要给全员read_all/write_all，也不要重分配历史客户。

### 4. 配置独立正式API（先不切企微）

服务器项目根目录从模板生成`.env.mail-production`并设受限权限，填写固定镜像、专用DB账号、模型供应商参数和实际可信来源CIDR；密码只在服务器保存。核对root_default的实际网段，不复制测试例子的172段。

创建独立`.private/mail-production/bridge.key`，以受限权限挂载到正式API和OpenClaw，保留密钥备份。不要覆盖原测试bridge.key。正式私有卷保存QiGang邮箱加密凭据及加密密钥，需一起备份，不能只保留授权码密文。

完成副本演练并在切换窗口执行经过审阅的正式迁移后，才启动候选编排：

```sh
cd /root/utide-intel
docker compose --env-file .env.mail-production -f compose.mail-production.yml up -d api
docker compose --env-file .env.mail-production -f compose.mail-production.yml ps
curl --max-time 10 --fail --show-error http://127.0.0.1:18002/health
```

该编排为候选，不是已验收生产模板；启动前核对端口18002未占用、两个网络存在、镜像及脚本齐全、原正式服务没有使用同名别名。不用`docker compose config`完整展开回传，以免泄露密码。health通过仅表示API/数据库连接，不替代功能验收。

### 5. 终端绑定QiGang邮箱

新API就绪、正式账号资源授权正确后，在交互终端执行：

```sh
docker compose --env-file .env.mail-production -f compose.mail-production.yml exec api \
  python -m scripts.bind_mail_account --userid QiGang
```

按终端提示核对邮箱、输入YES、隐藏输入授权码、填写本人签名。不要加-T、管道，不把授权码发到聊天。该绑定入口会登记同步请求，但本候选编排没有启动监听或同步任务，不会自行扫描或发送邮件。仅需草稿功能时保持监听关闭；后续增加收信功能另行启用唯一权威监听。

### 6. 受控切换QiGang企微入口

先备份实际OpenClaw配置和插件/通道文件。核对真实发送人是否由可信映射转为QiGang，保留大小写；不从模型或表格指定身份。安装统一版本CRM插件、邮件Skill和经过版本/结构检查的文件上传补丁。

正式API地址为`http://utide-mail-production-api:8000`；CRM插件bridgeKeyPath指向OpenClaw内独立正式桥接密钥挂载。插件现为单一后端配置，直接修改apiOrigin会影响所有使用该插件的路由。因此：

- 首期生产切换时，明确将该插件用于QiGang正式入口；nep测试API和监听继续存在，但原聊天测试入口可能随插件后端更改而改变。
- 若要求nep与QiGang同时保留各自聊天环境，先实现并验证按可信身份/agent选择后端的受控路由或独立网关实例，不能假设修改一条地址即可双环境并存。
- main默认路由、其他成员绑定及现有服务不整份覆盖；不同时启动相同机器人账号的独立bot。

受控重启后检查插件加载、本人身份、邮箱状态，再试2行名单。不得把上传成功当作全部邮件已生成或保存。

### 7. 小范围正式验收

QiGang提交2行已批准测试联系人 → 校验预览 → 明确生成 → 修改一封 → 完整审核 → 确认存草稿。到qigang邮箱逐封核对收件人、正文和签名；确认未发送。重复确认不增加草稿；冲突/禁联行跳过；其他账号不能按批次ID读取。以上通过后再逐步扩大到每批100行。

## 回退顺序

停止新批次接入及正在执行的写入任务 → 保存批次/单封操作状态 → 恢复原固定API/插件/密钥路径与OpenClaw路由 → 按通道补丁备份清单恢复并核对哈希 → 重启并核验原测试链路。

已经保存的草稿保留，不自动删除或重复写入。结果不明按操作ID核对邮箱；不要为重试清操作表。数据库升级回退先停新写入、按备份和新业务差异制定恢复，不能简单DROP新表。原nep测试卷、PG容器和开发PG均不删除，不运行down -v或Docker全局清理。

## 下一次继续工作的起点

1. 阅读本文件、`mail-batch-deploy.md`、`sales-leads-test-guide.md`与两份设计/计划进度文件。
2. 统一交付方合并线索/批次版本并重新跑回归，只出一个包。
3. 用户在服务器运行真实PG隔离schema测试并回传结果。
4. 完成正式迁移及副本演练，再安排QiGang邮箱绑定和入口切换。当前不要仅修改DB_NAME直接上线。

## 执行手册：020/021 迁移、副本演练与 dev→正式切换

2026-10-20 新增。正式迁移已编制为 `sql/020_mail_production_upgrade.sql`、`sql/021_message_id_constraint.sql`（可选放行），执行入口 `scripts/migrate_mail_production.py`，编制依据见[正式结构核对结果](mail-production-schema-review.md)末节对齐清单。以下命令按顺序执行，任一步骤报错即停止，不跳过、不用 `IF NOT EXISTS` 或改库名绕过。

### 0. 只读清点现状（不回传 secret 值）

先确认企微机器人 id/secret 与插件后端当前落在哪，再决定改哪里。以下命令只输出环境变量名与配置键路径/类型，不输出任何 secret 值：

```sh
docker inspect --format '{{range .Config.Env}}{{println (index (split . "=") 0)}}{{end}}' openclaw_20260312 | sort
docker exec openclaw_20260312 node -e "const c=require('/root/.openclaw/openclaw.json');const w=(o,p='')=>Object.entries(o||{}).forEach(([k,v])=>{v&&typeof v==='object'?w(v,p+k+'.'):console.log(p+k+' ('+typeof v+')')});w(c)"
docker exec openclaw_20260312 node -e "const c=require('/root/.openclaw/openclaw.json');const e=(c.plugins&&c.plugins.entries||{})['utide-crm-tools']||{};console.log(JSON.stringify({apiOrigin:e.config&&e.config.apiOrigin,bridgeKeyPath:e.config&&e.config.bridgeKeyPath}))"
docker inspect --format '{{range $n, $net := .NetworkSettings.Networks}}{{println $n}}{{end}}' openclaw_20260312 pg_container
docker network inspect --format '{{range .IPAM.Config}}{{println .Subnet}}{{end}}' root_default
```

需在这三步后确定三件事：企微通道用的是哪个机器人账号、正式入口是否与独立 `wecom-bot.mjs` 同账号（同账号只能有一个接收端）、`PRODUCTION_BRIDGE_NETWORKS` 应填的实际网段。密钥值只在服务器上写，不贴到聊天或文档。

### 1. 把新增文件放到宿主机工作目录

本次迁移文件不在已冻结的 `utide-mail-leads-batch-20261020-v1` 包里，也不重建镜像：把 `sql/020_mail_production_upgrade.sql`、`sql/021_message_id_constraint.sql`、`scripts/migrate_mail_production.py` 拷进宿主机工作目录（例如 `/root/utide-intel`），迁移由管理员身份在宿主机执行，不通过应用容器。不要往已冻结包上叠加文件后重打 tag。

工作目录必须是**仓库子集**，需同时含 `app/`（迁移脚本会 `from app.db import DB_CONFIG`）、`scripts/`、`sql/` 与 `requirements*.txt`；只有那三个新文件会因缺 `app` 报 `ModuleNotFoundError: No module named 'app'`。

配对的环境文件（`chmod 600`，只由管理员持有，值与正式应用角色分开）：同时定义 `PGHOST/PGPORT/PGUSER/PGPASSWORD`（供 pg_dump/pg_restore）与 `DB_HOST/DB_PORT/DB_USER/DB_PASSWORD`（供运行器），迁移用管理员角色，不用正式应用角色。

### 2. 备份正式库并恢复演练副本

```sh
set -a; . /root/utide-intel/.env.migrate-admin; set +a
mkdir -p /root/utide-backups && umask 077
pg_dump -Fc -d utide_crm -f /root/utide-backups/utide_crm-$(date +%Y%m%d-%H%M%S).dump
createdb utide_crm_rehearsal            # 已存在则先核对，不覆盖
pg_restore -d utide_crm_rehearsal --no-owner --no-privileges /root/utide-backups/utide_crm-*.dump
```

副本任务不得连接正式邮箱、不得写正式 CRM 写入端；仅做数据库演练。

### 3. 演练：基线 → 应用两次 → 校验

```sh
cd /root/utide-intel
python -m scripts.migrate_mail_production --database utide_crm_rehearsal --rehearsal --mode preflight
python -m scripts.migrate_mail_production --database utide_crm_rehearsal --rehearsal --mode snapshot --snapshot /root/utide-backups/rehearsal-baseline.json
python -m scripts.migrate_mail_production --database utide_crm_rehearsal --rehearsal --mode apply
python -m scripts.migrate_mail_production --database utide_crm_rehearsal --rehearsal --mode apply
python -m scripts.migrate_mail_production --database utide_crm_rehearsal --rehearsal --mode verify --snapshot /root/utide-backups/rehearsal-baseline.json
```

判据：preflight 无缺失对象与冲突对象；第二次 `--mode apply` 必须返回 `already_applied`（重复执行结果一致）；verify 的 `state` 为 `ok` —— 7 张保留表行数与 max(id) 不变、`mail_pilot_messages` 22 列顺序正确、`business_lead_id` 无孤儿、事件表线索关联数均为 1。021 在副本上另行单独演练一次（见下条），确认删除约束可用且不阻塞 020 结果。

若宿主机缺 psycopg 依赖，改用候选镜像以宿主网络执行。注意挂载点必须是含 `app/`、`scripts/`、`sql/` 的仓库子集目录，凭据经环境变量传入，不写进命令历史：

```sh
docker run --rm --network host -v /root/utide-intel:/app -w /app \
  -e DB_HOST=127.0.0.1 -e DB_PORT=5432 -e DB_USER -e DB_PASSWORD \
  utide-mail-leads-batch:20261020-v1 python -m scripts.migrate_mail_production --database utide_crm_rehearsal --rehearsal --mode preflight
```

### 4. 正式库应用

```sh
python -m scripts.migrate_mail_production --database utide_crm --mode preflight
python -m scripts.migrate_mail_production --database utide_crm --mode apply     # 只应用 020
```

仅在确认无外部程序依赖 `customer_email_interactions_message_id_key` 或 `ON CONFLICT(message_id)` 之后，才单独放行 021：

```sh
python -m scripts.migrate_mail_production --database utide_crm --mode apply --confirm-message-id-drop
```

021 不放行不影响首期单邮箱使用；不确定就保持 020 状态，不要先删约束再评估。应用期间建议留停写窗口，并先核对原 18000/18001 服务是否写这些表。

### 5. 专用应用角色与最小授权

角色密码只在服务器设置。以下为起点模板，**需按正式服务实际 SQL 收紧到具体对象**，不给全员 `read_all/write_all`，不给 DDL/建库权限，不重分配历史客户：

```sql
CREATE ROLE utide_mail_app LOGIN PASSWORD '<服务器上设置>';
GRANT CONNECT ON DATABASE utide_crm TO utide_mail_app;
GRANT USAGE ON SCHEMA public TO utide_mail_app;
-- 按实际服务用到的表/序列逐项授权，不使用 ALL TABLES
GRANT SELECT, INSERT, UPDATE ON customer_email_interactions, mail_pilot_sync, mail_pilot_actions,
      leads, lead_contacts, lead_conversions, mail_batches, mail_batch_items,
      user_resource_permissions, access_request_nonces, resource_access_audit,
      customers, contacts, agent_users, lead_screening_results, customer_candidates, outreach_email_events
  TO utide_mail_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO utide_mail_app;
-- 本人资源授权独立于管理员角色
INSERT INTO user_resource_permissions(wecom_userid, resource, scope) VALUES
  ('QiGang','crm','read_own'), ('QiGang','crm','write_own'),
  ('QiGang','mail:qigang@utidebio.com','read_own'), ('QiGang','mail:qigang@utidebio.com','write_own')
ON CONFLICT DO NOTHING;
```

### 6. 正式 API（先不切企微）

按第 4 节命令起 `api` 并做 health；`PRODUCTION_BRIDGE_NETWORKS` 填第 0 步核对到的实际网段，`./.private/mail-production/bridge.key` 独立于测试密钥。此时不绑邮箱、不发信、不启动监听与第二套同步。health 只表示 API 与数据库连通。

### 7. 绑定 QiGang 邮箱

`docker compose --env-file .env.mail-production -f compose.mail-production.yml exec api python -m scripts.bind_mail_account --userid QiGang`，交互核对邮箱、YES、隐藏输入授权码、本人签名；不加 `-T`、不走管道、不贴授权码。正式编排只起 API，因此只登记同步请求、不自行扫描或发送。

### 8. OpenClaw 从 dev 切正式：插件后端与企微机器人凭据

1. 备份实际 OpenClaw 配置、插件与通道文件（`openclaw.json`、`extensions/utide-crm-tools`、通道补丁清单）。
2. 合并插件配置：`apiOrigin` = `http://utide-mail-production-api:8000`，`bridgeKeyPath` = OpenClaw 内独立正式桥接密钥挂载点（不复用测试密钥路径）。
3. 按第 0 步确认的字段写入**正式**企微机器人 id/secret；不关闭信任或完整性校验，不同时启动相同机器人账号的独立 bot。
4. `main` 默认路由、其他成员绑定与现有服务不整份覆盖。
5. 受控重启后核对插件加载、本人身份、邮箱状态：私聊应命中 `wecom-crm`、`matchedBy=binding.peer`、会话 `dmScope=per-channel-peer`。
6. 只试 2 行已批准名单，到 qigang 邮箱逐封核对，确认只生成草稿、未发送；上传成功不等于全部邮件已生成。

已知影响：插件当前只有一个后端地址，切到正式后原 nep 测试聊天入口的后端会随之改变。若要求 nep 与 QiGang 双环境并存，先实现受控路由或独立网关实例，不能只改一条 `apiOrigin`。

### 9. 回退与不做清单

- 回退顺序：停止新批次与新写入 → 保存批次/单封操作状态 → 恢复原固定镜像、插件配置、密钥路径与 OpenClaw 路由 → 按补丁备份清单恢复并核对哈希 → 重启并核验原测试链路。
- 数据库回退：先停新写入，按备份与新业务差异制定恢复，不简单 DROP 新表——新产生的业务数据不会因删表自动恢复。021 若需回退，加回同名唯一约束前先确认现存数据不存在重复 Message-ID。
- 已保存草稿保留，不自动删除、不重复 APPEND；结果不明按操作 ID 核对邮箱。
- 本手册内不执行：删除 PG 容器/私有卷、`down -v`、Docker 全局清理、把 `dev/init.sql` 或旧 `016` 套到正式库、给全员授权、改动 `main` 默认路由。
