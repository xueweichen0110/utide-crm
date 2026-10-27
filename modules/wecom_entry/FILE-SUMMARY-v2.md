# 企微入口v2 · 文件接收汇总与疑似查重修订

本页为上一修订的历史说明。最新邮箱解耦以 [MAILBOX-DRAFTS-v2.md](MAILBOX-DRAFTS-v2.md) 为准：CRM查重不再是普通邮件生成/保存的前置条件，新批次也不自动登记线索。

仍为v2；修订标识 `file-summary-fuzzy`。旧v1、旧天气版/旧汇总版v2发布包不改写。新包保存在本地 `dist/wecom-entry-v2-file-summary-fuzzy/`，压缩包名仍为 `utide-wecom-entry-20261022-v2.tar.gz`。

**本包需要同时更新后端API、入口helper和职责段落。只装入口补丁不能修复表头解析。** 不改变数据库结构、邮箱凭证、客户归属、审批token或人工发送规则，不需要迁移数据库，不需要重建邮箱IDLE服务。

## 用户看到的结果

正常：

> 读取到6条客户记录，请继续发送处理要求。

有异常，仅展开异常：

> 读取到6条客户记录，其中：
>
> - **甲公司**：缺少邮箱，请补充。
> - **乙公司**：与某某公司邮箱重复，请核实。
> - **丙公司**：公司现有客户名单中已存在，跟进销售为张三，具体事宜可与他核实。
> - **丁公司**：发现名称相近的现有客户，跟进销售为李四，请与他核实是否为同一家公司。
>
> 请继续发送处理要求。

仅显示实际结果，不罗列正常客户、邮箱、表头行号或内部批次。归属未明确则提示联系管理员；CRM查询失败明确说“查重暂未完成”，不当作无重复。文件只接收、解析和保存本人批次，未调用模型、登记CRM或生成邮件。后续10分钟内文字要求关联该文件，原有隔离、取消和引用文件流程保持。

## 实现与数据范围

- `app/mail/batch_xlsx.py`：在前20个物理行寻找唯一同时包含公司名称、邮箱的表头，兼容标题/空行；区分未找到、多处表头和重复字段。仍保持8MB压缩限制、32MB解压限制、最多100联系人、禁止公式与外部实体；无值的已映射业务行不计数。缺字段和重复邮箱以公司名说明。
- `app/mail/batch_preview.py`：CRM只读事务查询，仅向业务层返回“已存在/疑似相近”和跟进销售姓名；授权入口要求本人CRM读取权限，但冲突查询可查公司范围存在性与销售姓名，这是本次明确授权的最小披露。没有全库详情接口。精确匹配规范化公司名或联系人邮箱，额外查询当前schema中的已有企微客户快照（若存在）。模糊候选公司名只在服务器内用于比较，不返回给模型或用户。
- 疑似匹配：使用标准库相似度计算，不调用模型、不增加数据库扩展。规范常见公司后缀和Pharmaceutical/Pharma等写法；比较键至少4字符且不能只有Pharma等通用词。限定清理后前3字符相同的候选，每个数据源每条最多25个，排序后取26个以检测超限；相似度阈值0.86。候选过多、超时或查询失败明确提示人工核实，不静默当作没有重复。这是保守提示，不能覆盖所有简称、译名和前缀拼写差异。
- 客户候选查询统一使用NFKC规范全角字符，再按数据库LOWER规则提取前缀；快照沿用其既有casefold存储规则。此处使用已核实PG16中的内置 `normalize`，需要UTF8数据库，不安装扩展；见[PostgreSQL 16字符串函数](https://www.postgresql.org/docs/16/functions-string.html)。
- 精确命中优先，已存在的记录不再重复列疑似结果。疑似仅提示联系跟进销售核实，不被当作精确重复、不自动合并或修改归属；原有生成流程的归属/触达核验仍独立执行，可能因其他冲突暂停。
- `app/mail/batch.py`：上传直接返回程序汇总；用户要求生成后再次查重，已在客户名单中则跳过；查询失败则该条失败，不绕过校验继续生成。原有归属/禁联/触达检查仍执行。
- 入口原样返回带 `intake_summary` 标记的程序消息，不再加长说明；没有要求时不进入业务模型。

查重依据是当前API连接的数据库 `customers/contacts` 及已有 `wecom_customer_snapshot`，不是本包新接入的实时企微同步。服务器上未同步的客户无法被这次数据库查询发现；不能据本次包声称完成CRM实时同步。即使查询成功，零异常也不是“全公司绝对无重复”的保证。

## 1. 分开存放并校验新包

避免覆盖已经解压的旧版v2。将新包及sha256上传到 `/root/utide-intel/entry-v2-file-summary-fuzzy/`，执行：

```bash
cd /root/utide-intel/entry-v2-file-summary-fuzzy
sha256sum -c utide-wecom-entry-20261022-v2.tar.gz.sha256
tar -xzf utide-wecom-entry-20261022-v2.tar.gz
cd utide-wecom-entry-20261022-v2
sha256sum -c SHA256SUMS
cat RELEASE.txt
```

要求看到 `version=v2`、`revision=file-summary-fuzzy`、`backend_update_required=true`。这才是本次修订包。

## 2. 确认实际后端再构建增量API镜像

测试后端容器名沿用已核实的 `utide-mail-test-api-1`。先只读检查，记录当前image、启动配置和工作目录，供重建及回退：

```bash
docker inspect utide-mail-test-api-1 --format 'image={{.Config.Image}} id={{.Image}}'
docker inspect utide-mail-test-api-1 --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}'
docker inspect utide-mail-test-api-1 --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}'
```

不要猜正式API使用同一镜像；正式环境也应单独查明当前容器和镜像，以各自当前镜像为基底，保留既有产品资料与历史修复。

在本包解压目录构建测试API更新镜像；下面先给实际运行的image ID建立本地基底标签，避免拉取同名新镜像：

```bash
export UTIDE_API_BASE_ID=$(docker inspect utide-mail-test-api-1 --format '{{.Image}}')
docker tag "$UTIDE_API_BASE_ID" utide-mail-api:entry-v2-fuzzy-base
docker build --pull=false --build-arg API_IMAGE=utide-mail-api:entry-v2-fuzzy-base \
  -f Dockerfile.api -t utide-mail-api:entry-v2-file-summary-fuzzy .
docker run --rm --network none --entrypoint python \
  -e PYTHON_DOTENV_DISABLED=1 -e UTIDE_ALLOW_DB_TESTS=0 \
  utide-mail-api:entry-v2-file-summary-fuzzy \
  -m unittest tests.test_mail_batch_xlsx tests.test_mail_batch_preview tests.test_mail_batch
```

Dockerfile仅复制本轮后端代码和离线测试，不安装新依赖、不覆盖整份API、不改.env。以上只构建/测试，不切换运行服务。若基础镜像缺既有批量邮件模块依赖，应停止核对，不安装未经确认的其他版本。

## 3. 保留原Compose配置，只更新API镜像

根据第2步输出确认原Compose所有 `-f` 文件，保留它们和原项目名/环境设置。备份原覆盖文件。可将本包 `compose.api-image.override.yml` 放在最后，并设置：

```bash
export UTIDE_ENTRY_API_IMAGE=utide-mail-api:entry-v2-file-summary-fuzzy
```

然后在原Compose工作目录、沿用原有全部 `-f` 参数，最后追加本包覆盖文件，先运行 `config --services`，再只对 `api` 执行 `up -d --no-deps api`。本包不凭未知服务器配置自动拼接启动命令；应先核对第2步的实际配置文件列表，再执行重建。不要直接在解压目录运行完整 `docker compose up`，不要启动旧全功能scheduler，不重建IDLE或清理卷。

恢复测试API健康后再用相同方法处理正式API；正式API基底/输出tag要单独命名，不能默认与测试相同。同步两个环境均不迁移数据库。

## 4. 更新企微入口和两份职责规则

使用本包安装器，不运行旧展示/名单补丁脚本。实际Source未变化时：

```bash
export UTIDE_WECOM_PLUGIN='/root/openclaw-data/npm/projects/wecom-wecom-openclaw-plugin-18f843d908__openclaw-generation__g-7568b6c00499b705/node_modules/@wecom/wecom-openclaw-plugin'
python3 -m modules.wecom_entry.tools.patch_channel --plugin-dir "$UTIDE_WECOM_PLUGIN" --node-container openclaw_20260312
python3 -m modules.wecom_entry.tools.install_rules --workspace /root/openclaw-data/workspace/wecom-crm
python3 -m modules.wecom_entry.tools.install_rules --workspace /root/openclaw-data/workspace/wecom-crm-production
```

三项都预检通过后，逐项应用，保留输出备份路径：

```bash
python3 -m modules.wecom_entry.tools.patch_channel --plugin-dir "$UTIDE_WECOM_PLUGIN" --node-container openclaw_20260312 --apply --backup-root /root/utide-intel/plugin-backups
python3 -m modules.wecom_entry.tools.install_rules --workspace /root/openclaw-data/workspace/wecom-crm --apply --backup-root /root/utide-intel/plugin-backups
python3 -m modules.wecom_entry.tools.install_rules --workspace /root/openclaw-data/workspace/wecom-crm-production --apply --backup-root /root/utide-intel/plugin-backups
docker restart openclaw_20260312
docker exec openclaw_20260312 openclaw channels status --probe
```

若现有文件不是已发布v1/天气版v2的准确内容，安装器停止，先人工核对；不要直接覆盖。重启会短暂影响两个机器人。

## 验收与回退

- 上传截图布局的脱敏样例：第2行标题、第3行表头、6条联系人。仅得到总数和真实异常，等待要求，不自行展开表格。
- 缺邮箱、无效邮箱、相同/不同公司同邮箱、CRM已有客户和未知归属分别检查。查重失败不能说无重复，跨销售只显示跟进姓名；不能出现其他邮箱、来源、历史等细节。
- 用户要求生成后，已有客户跳过，新增目标继续原审批流程。确认/取消、重复上传、账号隔离、坏文件回归。正常用户仅请求读文件时，不自动生成/登记。
- 真实CRM查询与数据同步覆盖、实际工作簿、两个环境和邮件草稿链路均需服务器验收；本地离线测试不等同实机验收。当前本地未运行真实PG/IMAP，也未改服务器。
- 回退API：恢复记录的原镜像和原Compose文件，只重建API；不删批次或草稿数据。入口/职责使用本次备份分别还原并重启现有Gateway，不用最初入口安装前的旧备份误撤整套功能。
