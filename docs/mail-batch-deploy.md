# XLSX 线索批量邮件：集成与验收

2026-10-20。本地实现；未部署到服务器，未接入正式库/真实邮箱。此模块与独立销售线索及邮件连续性共用一次集成交付，不另出独立批量包，不覆盖冻结包。统一交付方需纳入本文文件清单并在最终合并后回归。原 nep 测试运行配置不因此自动改变。

## 功能

QiGang 上传 XLSX → 私有校验预览 → 明确开始后登记/复用本人销售线索 → 逐行生成邮件建议 → 修改/排除 → 展示完整收件人、主题和含签名正文 → 本人确认 → 保存本人邮箱草稿 → 原邮箱手动发送。

每批最多100行、8MB；一行一个邮箱。公司和邮箱必填。模板及填写说明在 `materials/mail-batch/`。用户提供资料不足不编造需求。只关联 business_lead，已有客户、跨人冲突或禁联对象跳过。保留现有单封邮件功能。

建议每次先生成2至3行确认风格，再生成其余行。生成和保存是独立任务，进度从数据库读取。审核每组1至10行；完整预览超过16000 UTF-8字节时要求减少行数或精简正文，不能用截断预览取得确认。每组确认10分钟有效，修改内容、签名或邮箱绑定后重新审核。

## 集成文件

- `app/mail/batch_xlsx.py`、`batch_store.py`、`batch_generation.py`、`batch.py`。
- `app/mail/pilot.py` 的 prepare_action/execute_reviewed_action；`app/mail/store.py` 按联系人细化草稿冲突，保留目标规范化与现有线索适配。
- `app/api.py`：新增 `mail_batch_action`、`mb.` 确认、`/api/agent/mail-batches/upload`，所有动作互斥；上传JSON读取限12MB，解码文件限8MB。
- `sql/019_mail_batches.sql`、`scripts/migrate_mail_batches.py`，依赖已经审阅的015/016/018测试升级。
- `utide-crm-tools/src/index.ts`、测试及源码生成的 dist。版本号由统一交付方一次确定，不能只更新API而保留旧插件schema。
- `openclaw-handoff/channel-ui/utide-mail-batch.mjs`、`scripts/patch_wecom_mail_batch.py`，以及新增 mail_batch_action JSON过滤的 `utide-wecom-ui.mjs`。
- `wecom-bot.mjs`（独立bot备用接入），`utide-first-contact-email/SKILL.md`及其整个 references目录。
- `materials/mail-batch/邮件名单模板.xlsx`、`README.md`、本说明、`tests/test_mail_batch*.py`、`tests/test_wecom_mail_batch*`。

不要打包 `.env`、`.private`、真实名单、邮箱正文、系统临时测试目录或模板生成时的 `.inspect.ndjson`。批量生成依赖镜像中保留 `openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/*.md`。固定这份资料的版本，生成行记录事实摘要；不能把模板检查文件当客户资料导入。

## 本地核验

Windows PowerShell（项目已有虚拟环境）：

```powershell
$env:PYTHONPATH='.;tests'
.venv/Scripts/python.exe -m unittest tests.test_mail_batch_xlsx tests.test_mail_batch_store tests.test_mail_batch tests.test_mail_batch_api tests.test_mail_batch_postgres tests.test_wecom_mail_batch_patch -v
node --test tests/test_wecom_mail_batch.mjs tests/test_wecom_ui.mjs tests/test_wecom_ui_dispatch.mjs
```

插件按已有 package.json 执行 `npm test`、`npm run build`；无 npm 命令时等价使用 `node node_modules/typescript/bin/tsc -p tsconfig.json` 和 `node node_modules/vitest/vitest.mjs run --config vitest.config.ts`。实际本机完成模拟回归和构建；Docker Linux引擎命名管道不存在，因此真实PG测试受保护跳过，不能声称019迁移通过。

## 服务器测试库先验收

先按 `sales-leads-test-guide.md` 构建包含线索与本批次模块的固定候选镜像，不覆盖旧镜像标签。以下变量应为统一交付确认的实际候选标签：

```sh
cd /root/utide-intel
export UTIDE_CANDIDATE_IMAGE='utide-mail-leads-batch:20261020-v1'
UTIDE_TEST_API_IMAGE="$UTIDE_CANDIDATE_IMAGE" \
docker compose -f compose.mail-test.yml run --rm --no-deps --pull never \
  -e UTIDE_ALLOW_DB_TESTS=1 api \
  python -m unittest discover -s tests -p test_mail_batch_postgres.py -v
```

仅允许连接明确的 `_test`/`_dev` 库；测试在随机隔离schema创建并移除合成对象，不连接IMAP。必须确认输出实际执行、未跳过。此集成测试包含019重复迁移、两名联系人共享一条线索、持久批次、本人访问隔离及重复确认。

通过后按线索版指南备份并受控暂停测试邮箱监听/写入，先完成018，再预检019，确认目标输出是 utide_test 后才显式应用：

```sh
UTIDE_TEST_API_IMAGE="$UTIDE_CANDIDATE_IMAGE" \
docker compose -f compose.mail-test.yml run --rm --no-deps --pull never api \
  python -m scripts.migrate_mail_batches --database utide_test

UTIDE_TEST_API_IMAGE="$UTIDE_CANDIDATE_IMAGE" \
docker compose -f compose.mail-test.yml run --rm --no-deps --pull never api \
  python -m scripts.migrate_mail_batches --database utide_test --apply
```

不对 utide_crm 执行本迁移。正式发布需统一交付方按实际结构另外编制正式升级，独立数据库账号、配置、私有存储、镜像及受控入口；本模块不修复历史客户归属，也不把测试白名单改成正式。

## 企微附件接入

已核对本地官方源码快照 `@wecom/wecom-openclaw-plugin` 2026.7.2：文件先由通道下载，再建立可信发送人/会话。名单补丁在此处使用 CRM 插件已有 apiOrigin/bridgeKeyPath 签名上传，上传前先进行权限预检；成功或失败后用说明替换文件消息，不把原始名单交给模型解析。

只在 default 账号、wecom-crm 私聊及精确匹配的会话中启用；后台还要求本人线索、邮箱权限和邮箱试验白名单。实际opaque企微发送人须通过现有可信映射转换到 QiGang，不能从表格或模型参数指定身份。其他路由与无关附件保持原通道行为。

在宿主机先定位真实插件目录，赋给 `UTIDE_WECOM_PLUGIN`，再预览补丁（不能拿本地源码快照代替实际安装）：

```sh
python -m scripts.patch_wecom_mail_batch --plugin-dir "$UTIDE_WECOM_PLUGIN" --node-container openclaw_20260312
```

版本/结构匹配、已有补丁备份后，才加 `--apply --backup-root /root/utide-mail-backups`。脚本只改 monitor及新增helper，保存原文件与哈希，不重启、不改信任设置、不覆盖OpenClaw配置。遇到版本或完整性校验拒绝停止并回退，不关闭校验。旧UI补丁与名单补丁分别有标记；JSON过滤helper由UI补丁按原指南更新。合并后再受控重启Gateway并确认插件加载。

多张非空数据表可以在附件消息注明 `工作表：名称`；客户端不支持附言时，只保留所需数据工作表后重传。不可让模型拿服务器文件路径代替上传。独立 bot 对 QiGang 的文件走邮件名单，其余成员保留参展商上传；不能与OpenClaw同账号重复接收。

## 最小真实验收

1. 测试账号上传2行合成或批准的联系人名单（受控测试收件地址）；返回预览且无新线索/草稿。
2. 明确生成所选行；核对线索、联系人、资料来源、语言和逐行状态；已有客户或冲突行应跳过。
3. 修改其中一封、排除一行；旧确认不能使用。重新审核完整正文，特别核对本人签名及收件人。
4. 本人确认后检查原邮箱草稿，确认主题/正文一致且未发送。重复确认不得多一份草稿。
5. 使用第二个受控联系人验证同一公司能生成不同联系人草稿。超时或结果不明不自动重写。
6. 模拟任务中断，再查询批次；生成用generate恢复所选未完成行，已确认保存用resume恢复。确认过期时不继续写入，先核对原操作并重新审核未执行项。

本批未增加自动周期任务。批量建议不自动联网查客户，不自动发送邮件。

## 恢复和回退

建议生成失败可选行重试；已创建或结果待核对的草稿不能重试APPEND。每次外部写入前后分别持久化状态，结果不明先按 mail_pilot_actions 操作ID核对邮箱中的 X-Utide-Draft-ID 和 Message-ID。

断点在提案写入与批次行关联之间时，使用由批次确认、行、版本共同派生的操作ID找回本批提案，不领取其他单封或批次的审核授权。批次锁防止跨实例并发执行；后台任务重启后不偷偷继续写邮箱，需要查询并显式恢复，审核仍在有效期内才执行。

回退先停止新批次入口和正在执行的任务，再恢复固定API/worker/插件版本及通道补丁备份。保留新增表、操作记录及已创建草稿，不删表或自动删邮箱草稿；数据库数据回退按备份/差异另行处理。恢复通道前核对 manifest 中当前文件哈希，避免覆盖后来其他补丁。
