# 邮箱工具 v2：正式与测试部署

本说明独立于部署包。当前仅完成本地代码与离线测试，未操作服务器。两边使用同一份邮箱代码，保留各自数据库、绑定私有卷与业务镜像基底。不要复制正式授权码到测试环境。

## 1. 上传和构建

将压缩包及校验文件上传到 `/root/utide-intel`，解压到新目录，避免覆盖旧项目：

```sh
cd /root/utide-intel
sha256sum -c utide-mail-tools-20261022-v2.tar.gz.sha256
mkdir mail-tools-20261022-v2
tar -xzf utide-mail-tools-20261022-v2.tar.gz -C mail-tools-20261022-v2
cd mail-tools-20261022-v2
sha256sum -c SHA256SUMS
python3 -m scripts.build_mail_tools_images --environment both --apply
```

构建命令分别冻结当前正式、测试 API 镜像为基底，构建候选镜像并运行无网络测试，不切换运行容器。任何测试失败均先停止部署。

## 2. 数据库与备份

先按现有方式备份两边数据库、Compose/环境配置和邮箱私有卷。保留当前镜像 ID、部署入口和工作区规则备份。

已确认 UID 唯一键为 `(actor_userid,mailbox,folder,uidvalidity,uid)`。管理员先核对其他邮件写入程序没有依赖 `ON CONFLICT(message_id)`，再用数据库管理员在正式 `utide_crm`、测试 `utide_test` 分别检查并执行包内 `sql/022_mail_message_id_scope.sql`。不要用普通 API 账号提升权限执行。

迁移验证 UID 索引后移除旧 `customer_email_interactions_message_id_key` 全局约束，不删除邮件正文，不使用 CASCADE。若检查失败，先核实结构，不跳过初始化检查。

## 3. 生成每个环境的统一配置

两个现有 API 容器均需存在，以便检查私有卷隔离。以下操作只生成配置，不重建服务：

```sh
python3 -m scripts.prepare_mail_stack --environment production \
  --api-image utide-mail-api:20261022-tools-v2-production \
  --idle-image utide-mail-idle:20261022-tools-v2-production \
  --output-dir /root/utide-intel/.private/mail-tools-v2-production

python3 -m scripts.prepare_mail_stack --environment test \
  --api-image utide-mail-api:20261022-tools-v2-test \
  --idle-image utide-mail-idle:20261022-tools-v2-test \
  --output-dir /root/utide-intel/.private/mail-tools-v2-test
```

脚本从各自现有 API 保留完整名单、容量与映射，将模式设为 admin，保留原数据库及私有卷。原环境文件默认从现有部署目录查找；自定义路径可用 `--env-file` 指定。输出目录必须是新目录，生成后不要再次覆盖运行。

每边只维护自己的 `mail-settings.json`：`max_users`、`setup_mode`、`users`、`accounts`。它不保存授权码。`compose.base.json` 和运行配置可能包含数据库密码，仅保留服务器本地，禁止回传完整内容。

## 4. 逐环境切换

先测试环境，再正式环境。每边使用对应命令，不能混用数据库参数。

```sh
docker stop utide-mail-test-mail-idle-1
/root/utide-intel/.private/mail-tools-v2-test/mail-stack.sh up -d --no-deps --no-build api
docker exec utide-mail-test-api-1 python -m scripts.manage_mail_sync prepare --expected-database utide_test --apply
/root/utide-intel/.private/mail-tools-v2-test/mail-stack.sh up -d --no-deps --no-build mail-idle
/root/utide-intel/.private/mail-tools-v2-test/mail-stack.sh ps
/root/utide-intel/.private/mail-tools-v2-test/mail-stack.sh logs --tail 60 mail-idle
```

确认测试 API 健康、初始化成功及新邮件验收通过，再执行：

```sh
docker stop utide-mail-production-mail-idle-1
/root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh up -d --no-deps --no-build api
docker exec utide-mail-production-api-1 python -m scripts.manage_mail_sync prepare --expected-database utide_crm --apply
/root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh up -d --no-deps --no-build mail-idle
/root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh ps
/root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh logs --tail 60 mail-idle
```

`prepare` 保留正文、绑定和草稿，取消名单内旧自动历史任务，并允许首次连接建立实时起点；完成标记存在时不会再次重置。若初始化失败，保持监听停止，修正后重试该命令，不能先启动旧监听。API 应先健康再初始化；容器启动不代表健康检查已通过。

## 5. 更新两边规则和 Skill

在解压目录先检查；检查全部通过后应用。若提示未知版本，保留现场并核对差异，不强制覆盖。

```sh
for workspace in /root/openclaw-data/workspace/wecom-crm /root/openclaw-data/workspace/wecom-crm-production; do
  python3 -m modules.wecom_entry.tools.install_rules --workspace "$workspace"
  python3 -m modules.wecom_entry.tools.install_mail_skills --workspace "$workspace"
done

mkdir -p /root/utide-intel/plugin-backups
chmod 700 /root/utide-intel/plugin-backups
for workspace in /root/openclaw-data/workspace/wecom-crm /root/openclaw-data/workspace/wecom-crm-production; do
  python3 -m modules.wecom_entry.tools.install_rules --workspace "$workspace" --apply --backup-root /root/utide-intel/plugin-backups
  python3 -m modules.wecom_entry.tools.install_mail_skills --workspace "$workspace" --apply --backup-root /root/utide-intel/plugin-backups
done
docker restart openclaw_20260312
docker exec openclaw_20260312 openclaw channels status --probe
```

等待通道 reachable/running/works，使用新会话验收，避免沿用旧规则判断。首次触达 Skill 为1.7，询盘回复为1.2。产品参考资料保留；无需重复安装现有0.1.5业务插件或企微入口补丁。

## 6. 验收与日常管理

四个容器分别读取 `/app/app/mail/RELEASE.json`，`mail_code_sha256` 应一致：

```sh
for c in utide-mail-test-api-1 utide-mail-test-mail-idle-1 utide-mail-production-api-1 utide-mail-production-mail-idle-1; do
  echo "$c"
  docker exec "$c" cat /app/app/mail/RELEASE.json
done
```

每边验证：无收件人、无预设签名也能预览并确认保存普通草稿；不要求 CRM 身份或登记；草稿不算已发送。首次监听起点建立后，用新测试邮件验证实际发件和回信入库，重复同步不重复记录；不创建线索、不改客户归属或跟进状态。旧正文保留。QiGang 原绑定异常需单独核实，不能以容器正常代替用户验收。

实时起点是每个目录首次成功连接时，不回填该起点前的旧邮件。UIDVALIDITY 改变时停止并等待管理员核对，不静默跳过。无关联回信记录不等于对方没回复。

历史导入仅管理员显式触发，默认30天，例如正式用户 nep：

```sh
docker exec utide-mail-production-api-1 python -m scripts.manage_mail_sync history --userid nep --days 30 --expected-database utide_crm --apply
docker exec utide-mail-production-api-1 python -m scripts.manage_mail_sync status --userid nep --expected-database utide_crm
```

命令登记任务，不代表导入完成；监听回退轮询最长约15分钟，查看后续状态。测试使用测试 API 和 `utide_test`。支持明确指定30/90/365天，0表示全部可用历史。普通聊天同步不会登记历史任务。

新增人员时修改对应环境唯一的 `mail-settings.json`，另行授予本人邮箱权限并绑定；不要求 CRM 身份。随后用该环境 `mail-stack.sh up -d --no-build api mail-idle` 重建生效，仅 restart 不会加载新环境变量。授权码仍通过隐藏输入保存到加密私有卷，签名可直接输入英文句号结束留空。

## 回退

保留原部署文件和镜像，必要时用原入口恢复 API；工作区规则可从本次备份恢复。不要删除卷、清空表或使用 `down -v`。恢复旧 API 时先保持旧监听停止：旧版本不执行新实时范围门槛，可能重新导入历史。同步范围恢复应单独核对断点，不能直接盲目启动旧监听。
