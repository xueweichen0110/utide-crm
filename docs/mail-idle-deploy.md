# 邮箱到信自动入库：IDLE 监听部署指南

更新：2026-10-20。适用：现有 `/root/utide-intel`、`utide-mail-test-api-1`、`utide_test`。用户已实测 `nep` 邮箱的 CAPABILITY 包含 IDLE；这证明邮箱支持通知，不代表后台监听已安装。

**测试修复（2026-10-20）：冻结v1包中的 `test_preview_does_not_connect_and_empty_apply_fails` 模拟对象指向错误，服务器配置真实试验名单时会误启动监听，导致长时间等待，退出后报0!=1。测试前须将当前工作区修正的 [test_mail_idle.py](../tests/test_mail_idle.py) 上传覆盖服务器 `/root/utide-intel/tests/test_mail_idle.py`，再重建 mail-idle 镜像。修复改为替换CLI实际使用的名单函数，并用非空合成配置验证，全程阻止启动真实worker或修改信号处理。只改测试，不改监听业务代码/数据库，旧包不重打。若曾运行缺陷测试，停止后可能已有正常邮箱同步记录，应保留，不需清库；不会发送邮件。**

## 1. 这次实现什么

```text
客户来信 / 人工发送后出现在“已发送”目录
→ 邮箱通过 IMAP IDLE 通知后台
→ 复用 sync_user 的权限、UID 断点、批次和去重
→ 最终正文写入 customer_email_interactions
→ 现有 mail_pilot_messages 视图及 AI 邮件工具可查询
```

新增一个独立 `mail-idle` 容器，不开新端口。每人两条常驻只读连接，分别监听 INBOX、已配置的已发送目录；另有短期连接执行原同步。两人各自有通知队列，沿用本人邮箱授权。正常到信触发同步；没有到信时，每15分钟补查一次。IDLE 每9分钟续订，连接异常30秒后重连；启动及重连时补查，100条满批会继续处理可能剩余的邮件。

`idle_check(timeout=15)` 是等待本机连接上的通知，不是每15秒查询邮箱。网络、历史回填或服务故障会增加延迟，不承诺固定秒数。仅覆盖这两个目录；邮件规则自动移动到其他目录、垃圾箱或服务端不提供的历史不保证覆盖。

同步不调用 AI、不生成草稿、不发送邮件。客户归属过滤、本人邮箱权限和原邮件表结构保持原实现；线索状态仍可能依据已发送/回复事实更新。新回复的企微主动提醒与自动回复分析不在本次范围。

## 2. 上传、校验与备份

上传 `dist/utide-mail-idle-20261020-v1.tar.gz` 到服务器 `/root/utide-intel/`，解压到独立目录：

```bash
cd /root/utide-intel
tar -xzf utide-mail-idle-20261020-v1.tar.gz
cd utide-mail-idle-20261020-v1
sha256sum -c SHA256SUMS
```

全部 OK 后，先核对当前 Compose 差异：

```bash
diff -u /root/utide-intel/compose.mail-test.yml backend/compose.mail-test.yml
```

预期只新增带 `idle` profile 的 `mail-idle` 服务。若还有服务器自定义的数据库、网络、镜像等差异，保留那些自定义配置，仅合并新增服务。不要把 `.env.mail-test`、私有卷或整个 OpenClaw 配置替换成模板。

标准配置无额外差异时，再备份与复制：

```bash
mkdir -p /root/utide-intel/plugin-backups
chmod 700 /root/utide-intel/plugin-backups
cp -p /root/utide-intel/compose.mail-test.yml /root/utide-intel/plugin-backups/compose.mail-test.before-idle.yml
cp -a backend/. /root/utide-intel/
cd /root/utide-intel
```

首次安装时新增源码原本不存在；如果已经安装过同名监听文件，不重复覆盖，先核对现有版本。旧包不重打、不删除；本包不含数据库迁移、邮箱授权码或 CRM/企微插件升级。

## 3. 启动前检查

```bash
docker image inspect utide-dev-api --format '{{.Id}}'
docker inspect --format '{{.State.Running}}' utide-dev-postgres-1
docker inspect --format '{{.State.Running}}' utide-mail-test-api-1
docker compose -f compose.mail-test.yml --profile idle config --quiet
crontab -l 2>/dev/null | grep -E 'run_mail_pilot|utide-mail-test-sync'
grep -R -n -E 'run_mail_pilot|utide-mail-test-sync' /etc/crontab /etc/cron.d 2>/dev/null
```

当前基础镜像是本机已有的 `utide-dev-api:latest`；两个容器应为 true。若你通过 `UTIDE_TEST_API_IMAGE` 指定其他镜像，先核对它也在本机，且包含 r1 的 `app/mail` 同步功能。Compose 校验成功不应输出完整含密钥的配置。

旧每分钟 cron 文件 `deploy/cron/utide-mail-test-sync` 仅为备选，之前未收到安装回传。本次选择 IDLE，不能再新增同一邮箱的每分钟任务。若上述检查查出已启用的任务，先停用对应任务行；还需核实其他用户/外部调度。不要启动旧全功能 `scheduler_service.py` 替代。

## 4. 构建、离线测试、启动

```bash
cd /root/utide-intel
COMPOSE_BAKE=false DOCKER_BUILDKIT=0 docker compose -f compose.mail-test.yml --profile idle build mail-idle

docker compose -f compose.mail-test.yml --profile idle run --rm --no-deps --pull never mail-idle \
  python -m unittest discover -s tests -p test_mail_idle.py -v

docker compose -f compose.mail-test.yml --profile idle run --rm --no-deps --pull never mail-idle \
  python -m scripts.run_mail_idle

docker compose -f compose.mail-test.yml --profile idle up -d --no-build --pull never mail-idle
docker compose -f compose.mail-test.yml --profile idle logs --since 3m --tail 80 mail-idle
```

只构建/启动 `mail-idle`；API、OpenClaw 和开发数据库不需要重建或重启。镜像基于现有 API 镜像增加监听文件与 IMAPClient 3.1.0。该 BSD 依赖的官方 wheel 已随包提供并按 PyPI SHA256 校验；构建使用 `--no-index --require-hashes` 离线安装，不再拉 Python/Node 镜像或访问 pip 源。wheel 保留原许可文件。

测试预期11项通过；预览预期 mode=preview、users 中包含 nep，不会连接邮箱。正式启动后应有 starting、两个 listening（INBOX / Sent Messages）和 sync/status=ok。Docker 显示 Running 只代表进程在，不代替这三项业务检查。容器不设 API 健康接口。

## 5. 验收：不在聊天中要求同步

1. 测试客户邮箱回复之前的邮件；不要在企微提问，也不要手工运行同步脚本。
2. 查看上述监听日志，确认有新的 sync/status=ok。processed 是处理条数，不是客户回复/送达认定。
3. DBeaver 选择 utide_test，核对实际邮件正文、方向和时间。网络正常且无回填积压时，应在到信后较快出现；若未出现，保留日志检查，不先重复发多封邮件。

```sql
SELECT current_database();

SELECT folder, synced_at, last_uid, last_error
FROM public.mail_pilot_sync
WHERE actor_userid = 'nep' ORDER BY folder;

SELECT id, direction, subject, sender_email, recipient_emails,
       received_at, sent_at, customer_id, match_status, body_text
FROM public.customer_email_interactions
WHERE actor_userid = 'nep' AND mailbox = 'nep@utidebio.com'
ORDER BY id DESC LIMIT 5;
```

再在原邮箱人工发送一封测试邮件，检查 outbound 方向及最终正文。然后停止监听、让客户再发一封邮件、恢复监听，检查断线期间邮件补入且相同目录/UID 无重复。正文入库、客户关联和回复线程匹配分别验收；客户/联系人尚未同步时 unmatched 可能正常，不自动创造客户归属。

## 6. 新人接入、日常维护和回退

当前 `pilot_users()` 最多允许两名，先测试 nep，后加第二名。管理员登记用户/本人资源权限、可信企微身份映射、邮箱映射和试验名单，完成该人的邮箱授权；试验名单不能只靠路由获得。加入第二人仍使用已有私聊独立会话，不需要给每人部署一套 API。超过两人要另行调整人数限制并验收。

普通销售只授予所需资源的 read_own/write_own，不授予CRM read_all/admin。共享工作区只保存公司公共资料，不保存个人邮件、授权码或私人客户信息；本包不改变OpenClaw全局工具和共享工作区的安全边界。

`.env.mail-test` 变化必须重建容器配置，单纯 restart 不会重读 env_file：

```bash
docker compose -f compose.mail-test.yml up -d --no-build --pull never --force-recreate api
docker compose -f compose.mail-test.yml --profile idle up -d --no-build --pull never --force-recreate mail-idle
```

仅更新已加密保存的邮箱授权码时，重启监听可立即重连；现有同步断点保留。每个账号需要两条常驻连接及同步用短连接，后续扩大人数前核实服务端连接上限。两人隔离端到端联调按用户要求后置，但原权限代码继续生效。

停止/恢复监听：

```bash
docker compose -f compose.mail-test.yml --profile idle stop mail-idle
docker compose -f compose.mail-test.yml --profile idle up -d --no-build --pull never mail-idle
```

停止后可继续手工运行原 `scripts.run_mail_pilot --apply`。要完全回退，先停监听，再恢复备份的 Compose 文件。不要执行 `down -v`、删除私有卷或重置 mail_pilot_sync；也不删除现有业务表。日志按容器10MB×3轮转，只记录事件、账号、目录、计数和错误类型；不输出授权码、主题或正文。

## 7. CRM 同步是下一条链路

邮箱自动入库与 CRM 智能表格→PG 不是同一件事。已有 run_sync.py 是 PG→企微，不能修改其间隔就当作反向同步已完成。CRM 配置由用户稍后整理 `.env` 后提供，需完成客户/联系人真实字段及归属映射，再接入30或60分钟同步。具体前置检查见 [CRM 同步接入清单](crm-inbound-sync-handoff.md)。本监听部署包不启用旧 CRM 调度。

验证记录：本地50项离线邮件测试、12项权限测试已有通过记录，PG集成类未启用。v1测试引用缺陷单文件修复后，用户在服务器重建并回传11项测试全部通过（0.040秒）。mail-idle正式启动后INBOX/Sent Messages均listening，自动同步processed:1；用户在utide_test核对新测试收件正文并确认正常，新收件自动入库已验收。已发送自动入库、停机/断线恢复和完整客户回复处理仍待专项验收；没有直接登录服务器巡检。
