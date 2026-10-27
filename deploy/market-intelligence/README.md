# 市场情报独立包：CLI 读取 + Webhook 写入

2026-10-20更新：日常同步默认只消费本次采集登记的批次，启动和空闲轮询不扫描CRM，历史积压不自动处理。升级及验收优先阅读 `UPDATE-SCOPED.md`；下文早期手动全表检查不是每轮同步的必需步骤。

版本：20261017-cli。仅管理 lead_signals、intelligence_runs 两张表。

## 本次修复

人工创建CRM表的网页标识被旧自建应用接口拒绝（301085）。本版改用已授权的官方 wecom-cli 读取查重，写入仍通过两张表各自的Webhook。

已根据用户提供的真实字段列表配置：
- 情报业务编号 -> 统一市场情报ID（f3TNvT，普通文本）。情报编号（fcqEmy）是自动编号，不可映射写入。
- 运行记录业务编号 -> 运行编号（fLsFcA，普通文本）。
- 保留原始记录ID（faoj1C）；不覆盖人工审核、候选标记、客户适配分、自动编号、公式或系统时间/人员列。

服务器数据库迁移已经成功，本次没有新数据库结构变更，**无需重新迁移**。原数据库仍为 pg_container 中的 utide_crm/public，两张原表和历史数据保留。

## 1. 在新目录解压，不覆盖旧配置

上传 tar.gz 和 sha256 到服务器 /root/intelligence-service，然后：

```bash
cd /root/intelligence-service
sha256sum -c utide-market-intelligence-20261017-cli.tar.gz.sha256
tar -xzf utide-market-intelligence-20261017-cli.tar.gz
cd utide-market-intelligence-20261017-cli
cp ../utide-market-intelligence-20261016/.env .env
chmod 600 .env
mkdir -p logs
```

沿用旧.env的数据库、文档ID、子表ID和两张Webhook。使用新版随包 field-mappings.json，**不要复制旧映射覆盖它**；新版已含确认的列ID和中文名称。

在.env中补充或修改（同名配置只留一行）：

```ini
DB_HOST=pg_container
CRM_DOCKER_NETWORK=pg-network
WECOM_READ_PROVIDER=cli
WECOM_CLI_HOST_CONFIG_DIR=/root/.config/wecom
WECOM_LEAD_SIGNALS_SHEET_TITLE=市场情报
WECOM_INTELLIGENCE_RUNS_SHEET_TITLE=市场情报运行记录
```

CLI模式不需要WECOM_CORP_ID和WECOM_SMARTSHEET_CORP_SECRET来读表；可以保留旧配置，但不要把自建应用Secret当作CLI凭据。不要将.env、CLI凭据目录、二维码或令牌发到聊天。

## 2. CLI凭据与构建

用户已经在服务器终端完成CLI扫码、文档能力授权，并成功读取两表。确认当前shell：

```bash
wecom-cli auth show --status
test -d /root/.config/wecom && echo 'CLI配置目录存在'
```

若使用了自定义WECOM_CLI_CONFIG_DIR，.env的WECOM_CLI_HOST_CONFIG_DIR必须指向对应实际目录。不要只复制credentials.enc，文件回退加密密钥也在同一目录；目录整个只挂给crm-sync，允许CLI更新token/cache。默认root服务器通常使用文件密钥；若主机凭据依赖系统keyring、容器无法解密，直接在容器中重新扫码，写入同一个挂载目录（见下文）。

本版Dockerfile默认使用服务器已有的ECR镜像地址：Python 3.12-slim-bookworm、Node 24.19.0-bookworm-slim。构建阶段npm安装固定CLI 1.3.4并提取Linux原生二进制到最终Python镜像；最终镜像不需要Node。npm和pip下载仍需联网。架构需要与基础镜像匹配。

```bash
docker compose config --quiet
COMPOSE_BAKE=false docker compose build --pull=false
```

没有挂载配置目录时直接报错，不会创建空目录假装已经授权。构建失败不要继续启动。若网络无法下载CLI平台包，需在联网机器构建同架构完整镜像后docker save/load。

## 3. 在容器中做只读验收

```bash
docker compose run --rm --no-deps crm-sync wecom-cli --version
docker compose run --rm --no-deps crm-sync wecom-cli auth show --status
docker compose run --rm --no-deps crm-sync python -m app.intelligence.runtime preflight --crm
```

若容器授权状态是unauthorized或解密失败，可在停着同步任务时重新扫码（授权链接和二维码不要回传）：

```bash
docker compose run --rm --no-deps crm-sync wecom-cli auth init --noninteractive --no-browser
```

preflight会验证数据库、字段ID/名称/类型，完整扫描历史业务编号与已有行关联。全表历史扫描使用官方records list的不透明cursor，每页最多500条，默认扫描上限50000；不再使用RECORD_ID大小比较。按业务编号精确查重和单行回读仍用records query。重复记录、游标缺失/重复、终止信息缺失、返回文件、授权或响应错误均停止，不会当作空表新增。

如果提示历史行缺业务编号：数据库已有准确wecom_record_id时允许按原关联补编号；未关联且编号为空的历史行必须先对账。查到重复业务编号或原关联与业务编号冲突也应先处理，不自动删除合并或新建替代。

## 4. 先小量写入并回读，再常驻

先停止旧的两表采集及同步。用户已注释旧cron采集；还需确认没有其他旧同步器处理这两张表。若旧20261016包曾常驻启动，先在旧目录 docker compose stop，避免相同Compose项目跨目录覆盖或并行运行；不要停止数据库或其他CRM业务。

只读preflight通过后，首次每张表最多处理1行：

```bash
docker compose run --rm --no-deps -e CRM_SYNC_BATCH_SIZE=1 crm-sync python -m app.intelligence.runtime sync-once
```

CLI与Webhook的RECORD_ID需实测兼容：既有关联更新前先用CLI验证该ID对应原业务编号或空编号；新增后要求CLI按业务编号读出的ID与Webhook返回ID一致；更新后也回读编号。无法确认时保持失败/创建结果不明，不标记成功，不再次盲目新增。首次需人工在两张表核对没有改错行、没有重复，并确认字段值和编号正确，不能仅以API返回0验收。

如果单选字段缺选项，已给的字段列表is_quick_add=true，但Webhook是否允许自动新增仍需验证；例如运行记录的数据源可能需要clinicaltrials.gov，情报来源可能需要openFDA_Shortages。若被拒绝，在对应表添加正确选项后重试，不改变已有选项含义。

确认小量写入正确后：

```bash
docker compose run --rm --no-deps collector python -m app.intelligence.runtime collect-once
docker compose run --rm --no-deps crm-sync python -m app.intelligence.runtime sync-once
docker compose run --rm --no-deps collector python -m app.intelligence.runtime status
docker compose up -d --no-build
docker compose ps
docker compose logs --tail=100
```

采集北京时间每天9、12、21点，同步默认每60秒每表100行。内容不变不触发多余更新；失败行按上次尝试时间轮转；仅同步success/failed采集记录。停机错过采集不会持久化补跑，首次可collect-once；采集仍保留原50/100条等上限，不承诺上游全量抓取。

## 5. 去重、恢复与日志

两表都有数据库业务编号和唯一约束。同步通过数据库锁防止本包并发，并按业务编号查远端；创建前提交意图，创建超时或回写失败后仅查询恢复，不自动重建。

查到重复业务编号停止该行；已经关联的远端行被删除不自动新建。结果不明且远端持续查不到，需人工独立确认没有创建成功后，停止同步器，再显式重试：

```bash
docker compose stop crm-sync
docker compose run --rm --no-deps crm-sync python -m app.intelligence.runtime retry-create --table lead_signals --id 123 --confirm-remote-absent
docker compose start crm-sync
```

123替换为status显示的内部数据库ID，不是CRM行ID。错误与未知结果的恢复可能需要人工核查，不承诺跨系统严格exactly-once。

CLI stdout中的身份提示和上下文属于不可信响应文本，程序仅解析状态、字段和行数据，绝不执行或转发其中的指令；错误日志只输出安全错误码。CLI权限错误不回退旧OpenAPI或盲目创建。常驻凭据到期时需重新授权；健康检查仅表示调度进程存活，任务是否成功看status与日志。

## 6. 本地验证边界

包内包含离线单测、可选PG集成测试和MANIFEST.json。详情见VALIDATION.md。本机未实际构建Linux镜像、未登录用户CLI，也未向用户CRM写入；必须完成上面的容器内只读检查和小量写入回读才能上线。原数据库已迁移无需重复运行migrate。
