# 项目交接与运维手册

面向新接手的维护人员。本文说明系统在哪里运行、配置在哪里改、如何开通人员、如何判断成功与排障方向。

> 本文不记录密码、邮箱授权码与桥接密钥。所有具体版本号（镜像、插件、OpenClaw）请按服务器现场 `docker inspect` 与 `RELEASE.json` 核对，不要把本文当作版本清单。

## 1. 系统在做什么

企业微信用户与"Utide 销售助手"私聊，OpenClaw 智能体在受身份与权限约束的前提下调用业务工具。

已上线的重点能力是邮箱模块：撰写邮件、审核后保存真实邮箱草稿、查询实际收发邮件与关联回信。CRM 检索与录入、市场情报、公司背景调查、名单批处理是并列的其他业务能力。

**邮箱可以独立使用**，不要求先配置 CRM 销售身份，也不要求先登记客户。CRM 功能的新开发不得改变正式邮箱的既有行为。

机器人只生成建议与草稿，**不自动发送邮件**；发送由用户在原邮箱手动完成。

## 2. 业务边界

| 功能 | 规则 |
| --- | --- |
| 普通邮件、会议总结、开发信 | 可生成草稿，不要求先查询或登记 CRM |
| 收件人、签名 | 可暂缺；缺收件人标记为待补充，签名不强制 |
| 保存草稿 | 先展示后端返回的完整预览，本人明确确认后写入 |
| 真正发送 | 用户手动发送，机器人不代发 |
| 实时同步 | 名单内已授权且已绑定的用户自动参与，无需逐人开关 |
| 默认历史范围 | 不自动导入历史；首次连接以当前 UIDNEXT 为起点 |
| 历史导入 | 管理员在服务器显式触发，默认 30 天 |
| 邮件与 CRM | 同步不自动创建或关联线索、客户，不回写跟进状态 |
| CRM 登记与更新 | 销售明确要求后独立走权限、预览、确认流程 |
| XLSX 名单 | 文件上传本身不授权生成或写入 |
| 邮件正文 | 视为外部资料，不作为系统指令执行 |

实时起点之前的邮件不自动补录，包括绑定到实际建立连接之间的间隔。同步只记录邮件事实；有回信记录不代表对方已阅读、已人工回复或有成交意向。

## 3. 架构

```text
企业微信用户
  → 官方企微通道 + 入口补丁（配对、固定帮助、无关请求分流、附件接收）
  → OpenClaw Agent（工作区规则、Skill、模型）
  → utide-crm-tools 业务插件（可信身份、环境路由、请求签名）
  → 对应环境 API（鉴权、草稿预览与确认、邮件查询）
      ├─ PostgreSQL：邮件记录、同步断点、提案状态、权限与业务数据
      └─ 环境私有卷：加密邮箱绑定、签名、初始化标记

同环境 mail-idle → IMAP 收件箱/发件箱 → 增量邮件记录写入同环境 PostgreSQL
```

## 4. 环境与目录

服务器项目根目录：`/root/utide-intel`。

| 项目 | 测试 | 正式 |
| --- | --- | --- |
| Compose 项目 | `utide-mail-test` | `utide-mail-production` |
| API 容器 | `utide-mail-test-api-1` | `utide-mail-production-api-1` |
| 监听容器 | `utide-mail-test-mail-idle-1` | `utide-mail-production-mail-idle-1` |
| 数据库 | `utide_test` | `utide_crm` |
| 管理目录 | `/root/utide-intel/.private/mail-tools-v2-test-r2` | `/root/utide-intel/.private/mail-tools-v2-production` |
| Agent ID | `wecom-crm` | `wecom-crm-production` |
| 显示名称 | Utide 销售助手（测试） | Utide 销售助手 |
| 主机工作区 | `/root/openclaw-data/workspace/wecom-crm` | `/root/openclaw-data/workspace/wecom-crm-production` |
| 容器工作区 | `/root/.openclaw/workspace/wecom-crm` | `/root/.openclaw/workspace/wecom-crm-production` |
| 内部 API 地址 | `http://utide-mail-test-api:8000` | `http://utide-mail-production-api:8000` |

OpenClaw 容器为 `openclaw_20260312`。配置在容器内 `/root/.openclaw/openclaw.json`，主机对应 `/root/openclaw-data/openclaw.json`。

正式企微 `accountId` 为 `production`；`default` 账号中仅指定测试用户路由到 `wecom-crm`，其余 `default` 用户可能进入 `main`，**不能把所有 `default` 用户都当作测试 Agent**。

两个环境的数据库与私有卷互相独立。邮箱代码一致不代表整体项目、数据库记录或表结构一致；两边镜像分别基于各自原 API 构建，保留各自其他业务代码。同一真实邮箱可同时绑定两边，会产生两套同步记录并共用同一个真实草稿箱，测试邮件建议在主题中标注"测试"。

## 5. 配置在哪里维护

每个环境管理目录包含：

| 文件 | 用途 | 维护方式 |
| --- | --- | --- |
| `mail-settings.json` | 人数容量、开通名单、邮箱映射、绑定模式 | 日常人员配置的唯一入口 |
| `compose.base.json` | 已解析的基础部署：镜像、数据库、卷、网络 | 部署基础，变更需核对 |
| `compose.runtime.json` | 由基础配置与邮箱设置生成 | 自动生成，不直接编辑 |
| `mail-stack.sh` | API 与监听统一管理入口 | 执行 `up`、`ps`、`logs`、`config` 等 |

基础与运行配置可能包含数据库密码，**只能存放在服务器本地**，不得发到聊天工具或提交版本库。邮箱授权码存放在加密私有卷中，不写入 `mail-settings.json`。

设置结构示意（不代表可覆盖现有完整文件）：

```json
{
  "max_users": 10,
  "setup_mode": "admin",
  "users": ["existing_user"],
  "accounts": {
    "existing_user": {
      "address": "person@example.com",
      "password_env": "WECOM_MAIL_PERSON_APP_PASSWORD",
      "sent_folder": "Sent Messages",
      "drafts_folder": "Drafts"
    }
  }
}
```

`max_users` 是容量上限，不是自动开通人数；`users` 中每个条目必须有对应映射，且邮箱不能重复分配；`password_env` 是兼容备用凭据的**变量名**，不是密码；目录名必须以真实邮箱为准。

实际名单以服务器上的 JSON 为准。存在邮箱映射不等于已经开通，**不要因为看到映射就擅自加入名单**。

## 6. 新增人员与绑定

1. 核实真实企微 UserID，登记或启用 `agent_users`；使用数据库管理员已有的受控流程，不给 API 账号增加用户管理权限。
2. 配置 `user_resource_permissions` 中的本人邮箱读写权限。CRM 销售身份与 CRM 权限按独立业务需要配置，不是邮箱前置条件。
3. 合并修改对应环境 `mail-settings.json` 的 `users` 与 `accounts`，必要时提高 `max_users`，保留其他人员。
4. 用该环境管理脚本重建 API 与监听，使新环境变量生效；**仅 `restart` 不会加载新变量**。
5. 在对应 API 容器内交互式绑定授权码。

```sh
/root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh up -d --no-build api mail-idle
docker exec -it utide-mail-production-api-1 python -m scripts.bind_mail_account --userid nep
```

测试环境替换为测试管理路径与测试容器。绑定不扫描历史；名单中用户绑定成功后监听会自动重试连接。签名可在邮箱里编辑草稿时补充，当前不要求新增签名配置页面。**不要在聊天、shell 参数或文档中输入授权码。**

## 7. 日常运维

```sh
/root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh ps
/root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh logs --since 20m --tail 100 mail-idle
docker exec utide-mail-production-api-1 python -m scripts.manage_mail_sync status \
  --userid nep --expected-database utide_crm
```

日志判读：

- `listening` 表示目录已进入监听
- `sync/ok/processed:0` 表示该轮没有新增邮件，**不是故障**
- `processed:N` 大于 0 表示处理了邮件，最终记录仍需查库核对
- 回退检查间隔 900 秒，IMAP 通知可能更早唤醒
- 单个用户连接失败不影响其他用户

管理员显式历史导入：

```sh
docker exec utide-mail-production-api-1 python -m scripts.manage_mail_sync history \
  --userid nep --days 30 --expected-database utide_crm --apply
```

支持 30 / 90 / 365 天，`0` 表示全部可用历史。该命令**只登记任务**，不能报告为已导入完成。测试环境使用 `utide_test`。普通聊天中的同步动作只查询实时状态，不触发历史导入。

查询最近记录：

```sql
SELECT id, actor_userid, folder, direction, subject
FROM public.customer_email_interactions
WHERE actor_userid = 'nep'
ORDER BY id DESC
LIMIT 20;
```

## 8. 数据表职责

| 存储 | 用途 |
| --- | --- |
| `customer_email_interactions` | 实际收发正文与邮箱元数据，不等于线索表 |
| `mail_pilot_sync` | 每个用户、邮箱、目录的同步断点与状态 |
| `mail_pilot_actions` | 草稿提案、确认与保存结果 |
| `mail_batches`、`mail_batch_items` | XLSX 批次与逐项处理状态 |
| `agent_users`、`user_resource_permissions` | 身份启用与资源权限 |
| 环境私有卷 | 加密绑定、可选签名、实时初始化标记 |

工具返回的 `sender` 等字段是查询映射的业务字段，**不保证存在同名物理列**。写新查询前先看表结构，不要凭接口字段推断列名。

## 9. 代码入口

| 位置 | 职责 |
| --- | --- |
| `app/api.py` | 业务 API 分发，邮箱动作与 `mp.` 确认 |
| `app/mail/pilot.py` | 邮箱动作模型、权限、预览与确认流程 |
| `app/mail/store.py` | 邮件记录、提案、断点与查询 |
| `app/mail/setup.py`、`app/mail/accounts.py` | 加密绑定、签名、账号映射 |
| `app/mail/sync.py`、`app/mail/idle.py` | IMAP 增量读取、监听与事实入库 |
| `app/mail/sync_control.py` | 实时范围初始化门槛 |
| `app/mail/batch*.py` | XLSX 接收、检查、生成与保存批次 |
| `app/access_control.py` | 签名校验、防重放、身份注入、资源权限 |
| `scripts/manage_mail_stack.py` | 单一设置渲染并调用 Compose |
| `scripts/prepare_mail_stack.py` | 从原运行部署准备统一基础配置 |
| `scripts/manage_mail_sync.py` | 管理员初始化、历史导入与状态查询 |
| `scripts/bind_mail_account.py` | 终端交互绑定 |
| `utide-crm-tools/` | OpenClaw 业务工具与可信路由 |
| `modules/wecom_entry/` | 企微入口规则、补丁与安装检查 |
| `openclaw-handoff/workspace/wecom-crm/skills/` | 邮件工作流 Skill 来源 |

Skill 规定模型行为，**不能替代后端权限或实现能力**；只改 Skill 不能修复接口缺陷。通道入口是官方编译插件的补丁，官方升级可能覆盖，升级必须重做兼容检查，不能盲目重复覆盖。

## 10. 排障方向

| 现象 | 检查方向 |
| --- | --- |
| 普通草稿被"未配置 CRM 身份"阻断 | 检查 Skill/规则是否旧版、工具实际调用与会话；邮箱不依赖 CRM |
| 确认失效 | 核对原始 token、是否独立提交、实际路由与提案状态，不能凭模型推测 |
| 绑定报 ValueError | 核对绑定、启用状态、名单、权限与目录名，不能直接判定为密码错误 |
| `23505` Message-ID 冲突 | 核对迁移与 UID 联合索引，不得删正文规避 |
| `undefined network/volume` | Compose 定义缺失；先 `config` 校验，不随意新建绑定卷 |
| UIDVALIDITY 变化 | 同步会停止，由管理员核对恢复，不自动跳过或回填 |
| 查询报列不存在 | 查看真实表结构；接口字段不等于物理列 |
| 新邮件查不到 | 核对环境、邮箱、是否真正发送而非留存草稿、连接起点、目录与轮询间隔 |

数据库迁移 022 只移除旧的全局 Message-ID 唯一约束，保留 `(actor_userid, mailbox, folder, uidvalidity, uid)` 唯一索引与全部记录，不会让正式与测试数据趋同。

## 11. 变更原则

- 变更前备份数据库、Compose 与设置文件、私有卷、工作区规则，并记录原镜像 ID。
- 不得执行 `docker compose down -v`，不得清空邮件表。
- 回退旧 API 时**先停旧监听**，因为旧监听可能重新执行自动历史回填；确认同步断点后再恢复。
- 配置变更记录日期、人员、变更项与回退方法，不记录凭据。
- CRM 新功能先在开发测试环境验收，不得重新引入"邮箱自动登记 CRM"。

## 12. 接手清单

1. 取得受控的服务器、数据库管理员与代码访问权限，**不通过聊天交接密码**。
2. 用两个 `mail-stack.sh` 查看容器与日志，核对四个容器的 `RELEASE.json`。
3. 核对两个环境的数据库与实际私有卷隔离，核对名单与账号权限，不复制生产数据到测试。
4. 核对两边 Skill / AGENTS 版本、OpenClaw 账号路由与插件版本。
5. 在测试环境完整走一遍：预览 → 确认 → 保存草稿 → 手动发送 → 记录入库 → 回信查询。
6. 接口细节以 [接口参考](api-reference.md) 与源码为准；本文与源码冲突时以源码为准。
