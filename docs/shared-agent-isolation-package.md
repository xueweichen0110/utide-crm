# 共享正式 Agent 用户隔离增量部署包

> 2026-10-26已合并：日常阅读改用[shared-agent-user-isolation.md](shared-agent-user-isolation.md)。本文件因历史打包/测试依赖保留原路径，下方原文为版本记录，旧状态和命令不作为当前操作依据。

版本：utide-shared-agent-isolation-20261022-v1。
保留一个正式 Agent，不重新配对、不迁移数据库、不自动授予任何权限。
本包是现有正式邮件API的增量补丁，不是完整项目安装包。

## 包内文件

- `app/mail/accounts.py`：本次唯一业务源码补丁，取消cxw默认邮箱旁路。
- `Dockerfile.patch`：基于服务器当前正式API镜像构建新镜像，不安装依赖。
- `tests/`：本次权限、邮箱、API及相关回归测试。
- `references/`：Compose与env示例，仅作合并参考，不能覆盖运行配置。
- `runtime/SHARED_AGENT_PRIVACY.fragment.md`：合并到正式工作区的隐私规则。
- `docs/shared-agent-user-isolation.md`：详细边界、交叉验收和回滚说明。
- `RELEASE.json`、`SHA256SUMS`：发布范围与逐文件校验。

不含真实env、密钥、授权码、客户名单、邮件数据、私有卷或OpenClaw运行配置。

## 1. 校验并构建候选镜像

把压缩包及同名`.sha256`上传到服务器同一目录，然后执行：

```bash
sha256sum -c utide-shared-agent-isolation-20261022-v1.tar.gz.sha256
tar -xzf utide-shared-agent-isolation-20261022-v1.tar.gz
cd utide-shared-agent-isolation-20261022-v1
sha256sum -c SHA256SUMS
BASE_IMAGE=$(docker inspect --format '{{.Config.Image}}' utide-mail-production-api-1)
docker build --build-arg BASE_IMAGE="$BASE_IMAGE" -f Dockerfile.patch -t utide-mail-production:20261022-isolation-v1 .
```

先记录当前容器镜像ID、旧标签和现有配置，保留用于回滚；确认BASE_IMAGE确为当前正式API镜像，
不要用测试镜像或旧历史包代替。本包不更新CRM插件和企微通道代码。

候选镜像内运行核心回归（不挂载正式env或任何数据卷）：

```bash
docker run --rm --network none --entrypoint python utide-mail-production:20261022-isolation-v1 -m unittest tests.test_shared_agent_mail_isolation tests.test_resource_permissions tests.test_mail_terminal_binding tests.test_mail_pilot tests.test_mail_batch tests.test_mail_batch_store tests.test_bridge_transport -q
```

若基镜像没有相应测试依赖或现有辅助源码，检查与当前生产源码是否一致后再构建；
不能为让测试通过而挂载正式凭据或数据库。完整回归命令见详细说明。

## 2. 合并正式配置与邮箱权限

在现有`/root/utide-intel`部署目录操作，保留实际Compose中的网络、卷、DB账号与桥接设置。
仅把正式Compose的`environment.UTIDE_MAIL_PILOT_USERS`这一项改为：

```yaml
UTIDE_MAIL_PILOT_USERS: ${PRODUCTION_MAIL_USERS:-QiGang}
```

合并现有`.env.mail-production`：

- `UTIDE_PRODUCTION_API_IMAGE=utide-mail-production:20261022-isolation-v1`
- `PRODUCTION_MAIL_USERS=QiGang,cxw`（当前最多两人，按实际验收人员填写）
- 在现有`UTIDE_MAIL_ACCOUNTS_JSON`中保留QiGang条目，新增cxw条目，填写其真实邮箱和
  独立`password_env`名称，例如`WECOM_MAIL_CXW_APP_PASSWORD`。文件夹名称核实后填写。
- 不将授权码放入env；不复用其他人的邮箱、授权码或签名。

在数据库客户端确认连接`utide_crm`，由有权限的管理员执行以下SQL。
先将两处`REPLACE_WITH_REAL_CXW_MAILBOX`替换为映射中的真实小写邮箱地址，再选中执行：

```sql
BEGIN;
INSERT INTO user_resource_permissions (wecom_userid, resource, scope)
VALUES
  ('cxw', 'mail:REPLACE_WITH_REAL_CXW_MAILBOX', 'read_own'),
  ('cxw', 'mail:REPLACE_WITH_REAL_CXW_MAILBOX', 'write_own')
ON CONFLICT DO NOTHING;
COMMIT;
```

不要在Linux shell直接输入SQL。本包不自动执行此SQL，也不修改cxw现有CRM管理员权限。

## 3. 更新API并绑定本人邮箱

在现有部署目录运行，而不是解压包目录：

```bash
cd /root/utide-intel
docker compose --env-file .env.mail-production -f compose.mail-production.yml up -d --no-deps api
docker compose --env-file .env.mail-production -f compose.mail-production.yml ps
docker exec -it utide-mail-production-api-1 python -m scripts.bind_mail_account --userid cxw --history-days 90
```

确认显示的是cxw本人邮箱后，在终端隐藏输入授权码并填写本人签名。
本包不会启动邮件扫描、定时任务或发送邮件，现有同步部署方式保持不变。

## 4. 落实共享Agent运行限制并验收

将`runtime/SHARED_AGENT_PRIVACY.fragment.md`合并到实际正式工作区AGENTS.md顶部的优先规则区。
按详细说明核对按用户分私聊会话、禁用公共记忆检索、清理共享可读个人资料、限制任意文件/命令/会话历史工具。
不创建个人Agent，不改production到正式Agent的现有绑定，不整份覆盖OpenClaw配置。

这部分不能仅靠提示词保证，必须核对已安装版本的实际工具权限。规则合并后按现有流程刷新并用新会话验收。
通过详细说明中的双账号交叉验收后再扩大使用范围；cxw合法的CRM管理员查询不视为越权。

## 回滚

恢复已记录的旧镜像与本次修改前配置，保留数据卷。旧镜像有cxw默认邮箱旁路，
回滚时先从邮件开放名单移除cxw，并核对默认邮箱相关权限和配置；不要在旧逻辑下继续cxw邮箱验收。

本地已通过113项Python测试、4项Node测试及Compose YAML解析；服务器镜像构建、真实PG、IMAP、
通道附件、工具权限与共享会话仍待实际部署验收，部署包不表示这些步骤已经完成。
