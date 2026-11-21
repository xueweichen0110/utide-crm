<!-- docs-consolidated-20261026 -->
## 合并补充：源码接手与开发环境

本节归入原目录总览、双Agent手册、交接文档和旧邮件现状中仍有效的内容；具体安装命令保留在原版本记录，不作为当前环境一键执行脚本。

### 开发、测试、正式是三个概念

| 环境 | 典型用途 | API回环端口 | 数据库 |
| --- | --- | --- | --- |
| dev | 合成数据开发和回归 | 18000 | utide_dev |
| test | 真实企微/受控邮箱联调 | 18001 | utide_test |
| production | 正式人员业务 | 18002 | utide_crm |

测试库可以连接真实邮箱，不是天然的模拟环境。dev/test已记录复用开发PG容器，不能宣传为完全独立数据库实例。根目录通用Compose、隔离开发Compose、邮箱managed Compose不是可以任意混用的一组文件。

### 接手源码时如何避免覆盖运行数据

本地源码是开发主线，源码ZIP是带指纹的快照；容器、工作区和配置分别部署。接手先核对SOURCE_SNAPSHOT/发布清单、实际镜像ID、插件和工作区指纹，再合并特定代码差异。不用服务器全目录覆盖本地仓库，也不用源码ZIP覆盖openclaw-data、私有卷或正式配置。

源码发布不包含真实env、私钥、邮箱授权码、客户名单、邮件正文、运行会话和私人记忆。开发依赖、Git历史及发布包回滚材料各有用途，不把某份开发ZIP当成完整备份。

### Skill与完整角色文件如何维护

受管职责源是`modules/wecom_entry/runtime/AGENTS.fragment.md`，Skill源在`openclaw-handoff/workspace/wecom-crm/skills/`。安装到两个工作区并保留服务器团队定制；不要把历史完整AGENTS模板整份覆盖。个人业务资料不复制到共享Skill。

双Agent配置变更先读取服务器当前bindings、账号及工具策略，合并指定条目，不覆盖main原有行为。共享Gateway重启影响两边，插件重装还可能改变官方通道实际安装路径，后续补丁应重新定位。


核对日期：2026-10-26；2026-11-21 增补邮件关联与线索同步入口，见第 13 节。阅读对象：希望理解项目实现、配置和开发流程的产品负责人及维护人员。

本文以当前本地源码为依据，结合现有部署记录解释技术实现，不是服务器实时巡检报告。代码支持、打包完成、镜像构建、容器运行、真实业务验收是五种不同状态。QiGang 已完成绑定，以用户最新确认为准。

## 1. 先看项目由哪些部分组成

整个项目不是一个运行在 OpenClaw 里的大程序，而是多个进程通过接口协作。OpenClaw 不直接读写业务数据库，也不直接持有个人邮箱授权码。

| 部分               | 主要责任                            | 对应本地代码                                                        |
| ---------------- | ------------------------------- | ------------------------------------------------------------- |
| 企业微信通道           | 接收消息、可信发送人和附件，向原会话返回结果          | 官方企微插件及项目通道补丁                                                 |
| 入口适配模块           | 处理附件任务边界、保存意图、固定帮助和展示           | `modules/wecom_entry/runtime/`、`openclaw-handoff/channel-ui/` |
| OpenClaw Gateway | 维护连接、路由到 Agent、组织模型和工具调用        | 外部安装的软件，由 `openclaw.json` 配置                                  |
| Agent 和 Skill    | 定义岗位、业务方法及可用工具，指导模型生成内容         | 工作区职责片段、各 `SKILL.md` 和资料                                      |
| 业务插件             | 注册工具、校验可信上下文、选择后端、签名并发送 HTTP 请求 | `utide-crm-tools/`                                            |
| FastAPI 后端       | 校验请求、识别本人权限、分派邮件/名单/调查/CRM操作    | `app/api.py`、`app/access_control.py`                          |
| 邮箱业务层            | 查询邮件、保存和修改草稿、批次执行               | `app/mail/`                                                   |
| 后台监听             | 独立监听收发件箱并同步，不调用模型               | `scripts/run_mail_idle.py`、`app/mail/idle.py`                 |
| PostgreSQL       | 保存权限、邮件正文、同步断点、草稿动作和批次状态        | `app/db.py`、各 store、SQL迁移                                     |
| 邮箱服务器            | 保存真实收发邮件和草稿，由用户最终发送             | IMAP 企业邮箱                                                     |
| 调查服务             | 受控搜索、抓取、提取证据；可选 JS 页面渲染         | `app/mail/research.py`、`modules/iqs_search/`                  |

```mermaid
flowchart TD
  U[销售在企微私聊] --> C[企微通道和入口适配]
  C --> G[OpenClaw 按账号与绑定选择 Agent]
  G --> M[模型读取职责和 Skill]
  M --> T[utide-crm-tools 业务插件]
  T -->|签名 HTTP| A[对应环境 FastAPI]
  A --> P[身份与资源权限校验]
  P --> DB[(对应环境 PostgreSQL)]
  P --> E[本人 IMAP 邮箱草稿]
  P --> R[受控调查与批量生成]
  I[独立 mail-idle 进程] -->|监听收发箱| E
  I --> DB
  A -->|JSON 结果| T
  T --> M
  M --> C
  C --> U
```

数据库中的邮件记录是同步结果；邮箱里的草稿是外部真实对象。保存草稿不等于发送，数据库里有邮件也不等于客户已读。

## 2. 一个具体请求怎样走完

以“帮我写一封合作邮件”为例：

1. 企微通道获得真实发送人、机器人账号和消息文本。
2. OpenClaw 根据 `bindings` 把请求交给测试或正式 Agent。会话按发送人区分。
3. 通道入口识别用户原始消息中的保存意图。明确生成/修改邮件可以产生 `save` 授权，明确只展示产生 `no_save`；单纯上传或调查不能作为保存授权。
4. 模型依据 Skill 和公司资料组织主题正文，选择 `utide_agent_command`，提交结构化参数。
5. 插件从运行时上下文取得身份及环境，不从模型参数认领“我是某某销售”。
6. 插件对实际请求字节签名，附加可信通道签发的授权（若存在），发送到所选后端。
7. 后端认证请求、加载数据库中的启用用户及权限，分派到邮件服务。
8. 有效 `save` 授权走直接保存；`no_save` 仅展示；缺少有效授权时保留预览/确认路径，不擅自保存。
9. 邮件服务复查本人邮箱权限和内容，写入真实草稿箱，记录动作状态。
10. API 返回结构化结果，插件转交模型，通道向原会话展示。只有 `draft_created` 才表示草稿保存成功。

Skill 的作用是帮助模型做对步骤，真正的安全检查在插件和后端。写在 Skill 里的“不要越权”不能代替代码鉴权。

## 3. 模型参数、身份、配置分别从哪里来

| 数据 | 来源 | 例子 | 能否由聊天指定 |
| --- | --- | --- | --- |
| 业务内容 | 本轮用户请求及模型组织 | 主题、正文、真实工具返回的草稿ID | 可以表达业务要求，仍受格式及权限检查 |
| 可信通道身份 | OpenClaw 工具运行上下文 | `requesterSenderId`、`agentAccountId` | 不能用正文切换 |
| 路由及密钥路径 | 管理员插件配置 | `accountRoutes`、`bridgeKeyPath` | 不能由工具参数覆盖 |
| 数据库身份与权限 | 后端查询权限表 | `Principal`、`read_own/write_own` | 管理员维护 |
| 邮箱映射及绑定 | 后端配置和加密私有存储 | 用户对应邮箱、授权码 | 授权码只在服务器交互绑定 |
| 草稿保存意图 | 可信通道签名授权 | `x-utide-grant` | 用户可以表达意图，模型不能伪造授权 |

当前插件递归拒绝参数中的 `actor`、`userid`、`owner`、`save_grant`、`auto_save` 等身份/授权自声明字段。后端也有身份参数检查。

### 3.1 单封新邮件工具参数

以下是假数据，说明结构，不是可以替换真实编号直接执行的命令：

```json
{
  "mail_action": {
    "action": "draft",
    "to": "contact@example.com",
    "company_name": "Example Company",
    "subject": "Peptide collaboration",
    "body": "Hello,\n\nHere is the proposed message."
  }
}
```

该对象中没有人员身份、API地址或密码。普通邮件可以不传 CRM 目标，收件人可暂缺。用户主动选择关联CRM时，`target_kind/target_id` 必须成对提供，继续执行对象归属和联系人检查，不能失败后悄悄去掉目标绕过。

### 3.2 回复与修改不是同一种编号

| 参数 | 含义 |
| --- | --- |
| `message_id` | 本人已同步邮件的数据库整数ID，用于 `read` |
| `reply_id` | 本人真实来信的整数ID，用于建立回复线程 |
| `edit_id` | 本系统原草稿动作的UUID，用于续改 |
| `revision` | 后端发出的当前稿版本凭证，冲突处理和并发校验使用 |
| 邮件头 `Message-ID` | 邮件协议标识字符串，不是数据库整数ID |
| 邮箱 `UID` | 某文件夹内的邮件编号，须结合目录与UIDVALIDITY解释 |
| `batch_id/item_id` | 批次UUID及其中某行的编号 |

这些编号不能相互替代，只知道编号也不能获得访问权限。

### 3.3 工具结果怎样返回

插件使用 `fetch`，解析后端 JSON，返回 OpenClaw 工具结果：`content` 内是 JSON 文本，`details.status` 是HTTP状态，`isError` 反映HTTP失败。业务失败也可能是HTTP 200中的 `type:error` 或失败 `state`，因此不能只看HTTP状态。

常见结果：`draft_created` 已存稿；`preview_only` 未写入；`confirmation` 等待旧确认流程；`draft_merge_conflict` 要求处理冲突；`outcome_unknown` 外部写入可能部分成功，停止自动重试。

## 4. 插件提供哪些工具，具体做什么

源码入口：[`utide-crm-tools/src/index.ts`](../utide-crm-tools/src/index.ts)。本地 `package.json` 和 manifest 当前版本为 **0.1.8**，适配的 OpenClaw 开发依赖为 **2026.9.5**。这是本地版本，不直接证明服务器安装版本。

| 工具 | HTTP入口 | 能力 |
| --- | --- | --- |
| `utide_search_customers` | GET `/api/customers/search` | 受权限控制的客户查询 |
| `utide_search_contacts` | GET `/api/contacts/search` | 联系人查询 |
| `utide_search_ai_customers` | GET `/api/ai-customers/search` | AI客户池查询 |
| `utide_sales_intake` | POST `/api/sales-intake` | 销售业务录入 |
| `utide_search_intelligence` | GET `/api/intelligence/search` | 内部情报查询 |
| `utide_agent_command` | POST `/api/agent/chat` | 邮件、名单批次、调查及线索操作 |

`utide_agent_command` 是一个工具包含多个受验证动作，不是每个功能都新建一个插件：

| 动作组 | 当前主要动作 |
| --- | --- |
| `mail_action` | `status/sync/list/read/draft_read/draft/cancel` |
| `mail_batch_action` | `status/generate/edit/exclude/review/resume` |
| `research_action` | `search/fetch/summary/batch_start/batch_status` |
| `lead_action` | `search/ensure/convert` |
| `confirmation_token` | 兼容草稿、批次、转客户等确认路径，单独提交 |

插件用 TypeBox 声明参数 schema、类型及长度限制。后端再用 Pydantic 和业务校验复核。`/api/agent/chat` 拒绝同一次请求混合多个动作组，或把结构化动作与自由文本/确认混传。

GET参数用 `URLSearchParams` 编码进查询串；POST参数用 `JSON.stringify` 写入JSON请求体。地址来自配置；超时60秒，不跟随重定向。超时不证明后端未执行，需要查状态再决定下一步。

此外插件还承接：保存授权传递、草稿失败后停止本轮写入、冲突版本续接，以及指定业务Agent名单任务的 `before_tool_call` 拦截。它不负责搜索服务本身、生成模型正文、邮箱存储或SMTP发送。

代码里保留了旧单账号 `sender()` 辅助函数，但当前工具 `execute` 实际调用的是 `resolveBridge()`；不能仅看旧函数认定插件只支持测试账号。

## 5. 测试与正式怎样连接同一个 OpenClaw

这是同一个 Gateway 中的两个业务 Agent，加两条明确的后端路由。不是两套Gateway，也不是模型根据用户说的“正式/测试”临时选择地址。

```mermaid
flowchart LR
  T[企微 default 指定测试用户] --> TG[wecom-crm]
  P[企微 production 账号] --> PG[wecom-crm-production]
  TG --> RT[accountRoutes.default]
  PG --> RP[accountRoutes.production]
  RT --> TA[测试API :8000]
  RP --> PA[正式API :8000]
  TA --> TD[(utide_test)]
  PA --> PD[(utide_crm)]
```

注意：`default` 其他用户可能继续走 `main`，不是所有default消息都自动进入测试Agent。

需要配置两层路由：

1. OpenClaw `bindings`：哪个通道账号/用户交给哪个 Agent。
2. 插件 `accountRoutes`：这个可信账号和Agent组合对应哪个后端和密钥。

以下只演示插件配置片段，不能覆盖实际 `openclaw.json`。密钥路径是占位符，必须使用容器内真实的只读挂载位置：

```json
{
  "accountRoutes": {
    "default": {
      "agentId": "wecom-crm",
      "apiOrigin": "http://utide-mail-test-api:8000",
      "bridgeKeyPath": "/REPLACE_WITH_TEST_KEY_PATH"
    },
    "production": {
      "agentId": "wecom-crm-production",
      "apiOrigin": "http://utide-mail-production-api:8000",
      "bridgeKeyPath": "/REPLACE_WITH_PRODUCTION_KEY_PATH"
    }
  }
}
```

`resolveBridge()` 检查通道为 `wecom`、账号已配置、Agent正确、发送人存在、会话是该发送人的私聊。两条路由必须有不同Agent、origin、密钥路径；内容是否确实不同仍须运维核验。启用 `accountRoutes` 后失败不回退旧默认地址。

| 项目 | 测试 | 正式 |
| --- | --- | --- |
| 业务Agent | `wecom-crm` | `wecom-crm-production` |
| API容器 | `utide-mail-test-api-1` | `utide-mail-production-api-1` |
| IDLE容器 | `utide-mail-test-mail-idle-1` | `utide-mail-production-mail-idle-1` |
| 数据库 | `utide_test` | `utide_crm` |
| 已记录数据库主机 | `utide-dev-postgres-1` | `pg_container` |
| 宿主机回环端口 | `127.0.0.1:18001` | `127.0.0.1:18002` |
| 主机工作区 | `/root/openclaw-data/workspace/wecom-crm` | `/root/openclaw-data/workspace/wecom-crm-production` |

主机 `/root/openclaw-data` 对应 OpenClaw 容器 `/root/.openclaw`。主机文件路径和容器文件路径不能混用。

OpenClaw容器通过Docker网络和服务别名连接API容器的8000端口。宿主机18001/18002用于本机运维访问；容器里的 `127.0.0.1` 是容器自己，不能当另一容器地址。

工作区、数据、密钥及凭据分别维护，但两边共享Gateway和通道插件；重启或升级共享部分会影响两个机器人。若同一个真实邮箱被两边绑定，会共用外部邮箱草稿箱，数据库隔离不等于真实邮箱隔离。

## 6. 身份认证、签名和保存授权

### 6.1 普通请求签名

插件生成请求头：`x-utide-actor/chat/timestamp/nonce/signature`（完整名称分别为 `x-utide-actor` 等）。签名串按下面字段用换行拼接：

```text
timestamp
nonce
HTTP_METHOD
PATH_WITH_QUERY
ACTOR
single
SHA256(原始请求体)
```

再用对应环境桥接密钥计算 HMAC-SHA256。GET也签实际查询串，POST签实际JSON字节。

后端 `authenticate()`：检查真实连接来源私网白名单、时间误差不超过60秒、原始请求体和签名一致；将nonce写入数据库唯一记录以防重放；只允许私聊；随后读取管理员身份映射，加载 `Principal`。

原通道发送人保留在审计上下文，业务身份可能经 `UTIDE_BRIDGE_ACTOR_MAP_JSON` 映射。该映射只能由管理员配置。模型不能通过邮箱地址或名字推导授权身份。

### 6.2 保存授权是第二件事

请求签名证明“请求由可信插件以这个发送人身份发出”；`x-utide-grant` 证明“当前可信用户轮次具有保存或仅展示意图”。两者用途不同，也都不是邮箱授权码。

授权携带 `actor/session/task/intent/iat/exp/jti`，由通道签名，插件从本地受控文件读取并传递。后端验证签名、发送人、时间和字段格式；业务层结合任务、版本及持久化动作继续检查。它不是由模型填写的 `auto_save=true` 开关，也不是SMTP发送授权。

授权范围不等于“全世界只允许一封邮件”：批次任务有多项保存，实际防重复和状态领取由动作/批次存储负责。不要把所有授权笼统解释成一个请求用一次就销毁。

### 6.3 资源权限

`agent_users` 控制用户启用状态；`user_resource_permissions` 保存资源权限。邮箱使用 `mail:邮箱地址` 的读写权限；CRM销售身份和邮箱权限分开。主管CRM权限不自动赋予他人邮箱权限。

API `/api/` 中间件实施鉴权；`/health` 成功仅证明相应健康检查通过，不能证明某用户邮箱授权有效。

## 7. 邮箱后端如何执行

### 7.1 启动

API进程的典型启动入口：

```text
python -m uvicorn app.api:app --host 0.0.0.0 --port 8000 --no-proxy-headers
```

`app.api:app` 是模块中的FastAPI对象；Uvicorn接收HTTP请求，再交给路由函数。数据库连接来自进程环境中的 `DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD`，不是每次工具调用传数据库参数。

### 7.2 新建和修改草稿

`PilotService` 先验证名单、用户和本人邮箱权限，创建/领取持久化动作，再使用IMAP写入草稿箱。动作记录与外部邮箱写入不构成跨系统原子事务。

修改流程为：读取本人当前稿、精确核验草稿身份及内容版本、合并可兼容改动、追加新版、复查原稿、定向删除旧UID。保留UIDPLUS等安全条件；失败不按主题或最新时间随意选择一封覆盖。

当前本地代码除纯文本外，已增加受限制的HTML草稿处理和身份恢复逻辑，见 `app/mail/draft_html.py`、`app/mail/draft_recovery.py`。这不是任意附件/富文本无损编辑能力，实际支持边界按模块校验及真实验收确定。

若IMAP APPEND已开始后失败，可能已经生成新版，因此返回 `outcome_unknown` 并保留现场，不能自动重试或把剩下正文正确当替换成功。

### 7.3 后台同步

独立入口为 `python -m scripts.run_mail_idle --apply`。无 `--apply` 时只展示计划。它不通过OpenClaw触发，不调用模型，不发送SMTP。

每用户有两个目录监听线程和一个同步线程。通知唤醒 `sync_user()`；9分钟续订IDLE、15分钟兜底补查、出错30秒后重试。每目录单批最多100封，可能有积压时继续同步。

`sync` 工具动作登记同步任务，并不保证调用返回时邮件已入库。`status` 看持久化记录，也不是每次实时IMAP健康探测。历史范围与实时起点由同步状态和管理员管理入口决定，不能删除断点来“重试”。

## 8. XLSX、公司调查和批量生成

### 8.1 上传不靠模型读取服务器路径

可信通道接收文件后，对 `/api/agent/mail-batches/upload` 发起签名请求，JSON包含 `filename/content/sheet`，其中content是Base64。可先使用 `preflight:true` 核验权限。HTTP体上限12MB，解码后的XLSX上限8MB；单批最多100行。

后端将批次归属绑定本人邮箱。模型使用工具返回的 `batch_id` 操作，不能指定任意文件路径或猜测他人批次。当前允许公司名存在但邮箱待补；旧说明“邮箱必填”已不能作为当前普通名单生成规则。

### 8.2 调查调用

```json
{"research_action":{"action":"batch_start","batch_id":"REPLACE_WITH_REAL_BATCH_UUID"}}
```

后端先核验本人批次，再登记调查任务。当前本地 `JOB_POOL` 为每进程一个批次工作槽、每批最多3家公司并行；同公司按规范化公司名和官网分组复用结果。这不是独立分布式队列，重启恢复依靠持久化状态及再次触发。

Python把可信范围和操作编码为JSON，经标准输入交给 `modules/iqs_search/runner.mjs` 子进程。Node完成搜索/抓取后经标准输出返回JSON，Python解析并保存结果。这里的“工具”既有模型可见业务工具，也有服务内部适配器，不能混称模型直接拥有所有脚本。

当前本地搜索使用 `GlobalBasic`，必要时再 `GlobalAdvanced`；旧文档中的固定 `Generic` 属历史记录。每公司最多2次搜索、4个不同页面抓取，账本按本人和真实任务范围持久化。失败计入预算，换会话不清业务账本。引擎支持不等于海外主体命中率已达标。

### 8.3 Browserless是什么

IQS搜索负责找网址；普通HTTP抓取负责拿网页；Browserless负责可选的JavaScript页面渲染，不是另一个模型或搜索引擎。

当前抓取先取静态内容，在配置齐全且满足触发条件时调用 `BROWSERLESS_URL` 的 `/content`；凭据来自 `BROWSERLESS_TOKEN`。有超时、响应大小和目标验证等限制。渲染失败时若有静态证据可保留。它不会自动补齐所有联系人或绕过任意网站限制。

HTML 与 Browserless 的合并发布记录已归档；候选包不等于已上线，本轮没有取得 r2 线上验收输出。

### 8.4 批量生成的模型另算

`mail_batch_action.generate` 进入后端批量生成，`batch_generation.py` 读取批准的公司/画像/邮件规范/产品资料及当前行的有限调查证据，再调用模型客户端。不会自动读取整个OpenClaw会话。

客户端复用 `app.screening.lead_screening_runner` 中的配置，`KIMI_API_KEY` 等实际配置应按该模块和环境核对；不自动继承OpenClaw聊天模型。当前每次生成45秒超时、客户端不自动重试；供应商有usage时记录用量，没有时标为不可用，不自行估算缓存分拆。

调查、生成建议和保存真实草稿是三个不同状态，不能从“已收到批次”推断“全部草稿已保存”。

## 9. 为什么同时有 ts、js、mjs、d.ts

| 文件类型 | 含义 | 本项目例子 | 修改方式 |
| --- | --- | --- | --- |
| `.ts` | TypeScript，有静态类型的开发源码 | `utide-crm-tools/src/index.ts` | 修改源码后编译测试 |
| `.js` | JavaScript运行文件；既可能是源码，也可能是编译结果 | `utide-crm-tools/dist/index.js` 是TS编译结果 | 不单独手改本项目dist |
| `.mjs` | 明确按ES Module解释的JavaScript，可直接被Node执行/导入 | `bridge-routing.mjs`、`runner.mjs` | 本项目共享运行源码，须随包发布 |
| `.d.ts/.d.mts` | 类型声明，告诉TS某个模块有哪些接口 | `bridge-routing.d.mts` | 与对应接口保持一致，本身不执行业务 |
| `.json` | 清单、配置、schema或锁文件 | `package.json`、`openclaw.plugin.json` | 变更需同步代码和部署 |
| `.py` | Python服务与业务实现 | `app/api.py`、`pilot.py` | 随后端镜像发布 |
| `.md` | 文档、Skill、职责和批准资料 | `SKILL.md` | 指定安装到工作区才成为Agent材料 |

构建路径：

```text
src/index.ts
  → npm run build（tsc -p tsconfig.json）
  → dist/index.js ＋ dist/index.d.ts
  → 插件安装归档（包含共享mjs和manifest）
  → OpenClaw按package.json的extensions加载dist/index.js
```

`package.json` 的 `type:module` 使这个包中的 `.js` 也按ES Module解释；`.mjs` 无需依赖外层package设置，便于被通道和Node运行器复用。不是三套功能，也不是“TS比JS多一个服务”。

当前 `tsconfig.json` 使用 `NodeNext`、严格类型检查和 `outDir:dist`。插件Node版本条件与后端镜像自带Node是两件事，不能把后端Dockerfile中的Node版本当成OpenClaw网关版本。

## 10. 配置、文档和源码实际放在哪里

| 位置 | 保存什么 | 是否由Git源码更新自动改变 |
| --- | --- | --- |
| 本地仓库 | 开发源码、测试、模板、文档 | 是开发主线，未提交也可能参与发布 |
| 服务器 `/root/utide-releases/` | 解压的版本安装包 | 只有上传/解压新包才增加 |
| API和IDLE镜像 | 冻结的可运行后端代码及依赖 | 必须构建并切换镜像 |
| OpenClaw插件安装目录 | 业务插件、注册记录 | 按CLI安装流程更新；实际位置看plugins info |
| 官方企微插件目录 | 官方通道和项目受管补丁 | 安装器预检后更新；重装官方插件可能覆盖补丁 |
| 两个Agent工作区 | 安装后的Skill、公共资料、团队规则 | 由安装器发布，不自动追踪本地文件 |
| 服务器 `.private/`、Docker卷 | 配置、加密邮箱凭据等 | 独立维护，不能打进普通源码包 |
| PostgreSQL数据 | 权限和业务状态 | 镜像更新不等于数据迁移 |

本地 `docs/` 默认不是模型知识库。被打包器选入发布包，和被安装为Skill资料，是两件不同的事。根Dockerfile当前 `COPY . .`，而 `.dockerignore` 未排除docs，因此某些全量镜像可能附带文档；这不代表业务代码每次请求都读取docs。

## 11. 发布、排障与当前证据边界

共享组件与四个服务的发布关系按本地归档的双环境发布流程核对；具体版本按对应发布说明执行，不能把早期“所有包必须同一时刻切两边”套到所有更新。

一般顺序：核对需求/源码和运行基线 → 构建测试所需镜像 → 离线/容器回归 → 测试真实业务 → 按范围更新插件/通道/Skill/正式镜像 → 验收并记录 → 保留回滚。

仅改后端不必每次重装插件；新增模型可见动作或授权协议，可能需要同步插件、通道和Skill。只修改Skill也不能改变后端权限或修复IMAP错误。

| 现象 | 先核查 |
| --- | --- |
| 工具不可见 | Agent工具策略、插件注册、manifest与源码版本 |
| 403/身份拒绝 | 账号路由、Agent、会话、可信发送人、映射及资源权限 |
| 401/签名失败 | 实际来源IP、时钟、两边密钥、请求路径和字节 |
| 有正文但没存草稿 | `preview_only/confirmation/failed/outcome_unknown`、通道保存授权及本人写权限 |
| 改稿报重复 | 真实UID、完整草稿标识、UIDVALIDITY和邮件头；不能只选“最新” |
| 容器Up但不收信 | 各用户listening/sync日志、目录、绑定和同步断点 |
| 调查无结果 | 实际查询、引擎、原始候选与证据过滤、预算、超时和主体歧义 |
| 换了源码仍旧行为 | 运行镜像ID、已安装插件/通道/工作区指纹，而非本地文件时间 |

本轮完成静态调用链核对；未连接服务器、邮箱、PG或搜索供应商，未执行发布。此前本地测试和真实验收状态见各版本记录，不能把本文当作新增通过证明。

## 12. 后续读哪些文档

- [文档导航](README.md)：按学习、运维、开发和故障查找。
- [开发前核对流程](development-alignment.md)：新功能实施前对齐方法。

遇到冲突时，先核对用户最新要求和当前源码，再查相应版本的运行证据。日期新不必然覆盖所有旧功能，早期命令也不能直接用于当前服务。

## 13. 2026-11-21 增补：邮件关联与线索同步

第 1–11 节描述的是 2026-10-26 的运行状态。本轮新增入口：

| 入口 | 作用 |
| --- | --- |
| `scripts/mail_association_backfill.py` | 历史邮件与线索关联回填，默认只检查 |
| `scripts/mail_followup_worker.py` | 常驻 worker：邮件事件对账与投影 |
| `scripts/mail_webhook_sync.py` | 邮件表格 Webhook，默认检查 |
| `scripts/sync_one_ai_lead_20261119.py` | 单条 AI 线索同步 |
| `scripts/refetch_mail_headers_20261119.py` | 只读回取单封邮件头 |

对应实现：`app/mail/webhook_sync.py`、`lead_link.py`、`business_screening.py`、`identity_intake.py`、`lead_mail_state.py`、`threading.py`、`first_touch.py`、`followup_scope.py`、`followup_signal.py`、`reply_analysis.py`、`reply_projection.py`；`app/screening/intake_service.py`、`intake.py`、`followup.py`、`ai_lead_sync.py`；`app/mappings/ai_leads.py`、`wecom_cells.py`。

权限口径：共享线索池默认只读，写入需 `ai_crm` 显式授权；邮箱读取与线索写入是两项独立授权。详见[邮件关联与线索同步](mail-association-README.md)和[身份权限模块 README](identity-isolation-README.md)。
