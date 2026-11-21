# 接口参考（API Reference）

> 整理日期：2026-10-27；2026-11-21 复核新增邮件关联与线索同步模块未改动本文所述路由。本文描述**当前源码**的接口事实，不是需求目标。
> 权威来源：`app/api.py`、`app/access_control.py`、`app/mail/*.py`、`app/leads/service.py`、`utide-crm-tools/src/index.ts`。
> 修改接口行为时，同步更新本文与对应源码；本文与源码冲突时以源码为准。

## 1. 这份文档解决什么问题

系统里"接口"分三层，只导 FastAPI 的 `openapi.json` 只能拿到最外层，且**拿不到最关键的部分**：

| 层 | 内容 | 能否自动导出 |
| --- | --- | --- |
| L1 模型工具 | 6 个 `utide_*` 工具，模型只能看到这一层 | 否，工具 schema 由插件 TypeBox 定义 |
| L2 HTTP 路由 | 10 条 FastAPI 路由 | 部分可，但请求体是裸 `dict`，字段信息为空 |
| L3 命令网关 | `/api/agent/chat` 内的四类 action 协议 | **完全不能**，这是本文的主体 |

`/api/agent/chat` 的请求体在 [app/api.py](file:///d:/铭肽-PRO/app/api.py#L60-L68) 定义：

```python
mail_action: Optional[dict] = None
lead_action: Optional[dict] = None
mail_batch_action: Optional[dict] = None
research_action: Optional[dict] = None
```

四个 `dict` 的真实结构由 pydantic 模型在**服务层**校验，因此 FastAPI 自动生成的文档里这四条是空的。协议细节全部在这份文档里。

## 2. 调用链路

```
企业微信用户
   ↓ 私聊消息
OpenClaw wecom-crm agent（模型）
   ↓ 只能调用 6 个 utide_* 工具，不能直连 HTTP
utide-crm-tools 插件（Node）
   ↓ 用 bridge.key 对请求签名，注入可信发送人身份
FastAPI 后端（app/api.py）
   ↓ 中间件验签 → 解析 principal → 路由分发
业务服务（mail / leads / crm / intelligence）
```

关键约束：**模型永远不接触 HTTP 地址和密钥**。插件从运行时的 `toolContext` 取身份（[src/index.ts](file:///d:/铭肽-PRO/utide-crm-tools/src/index.ts#L38-L46)），从配置文件取 `apiOrigin` 和 `bridgeKeyPath`（[bridge-routing.mjs](file:///d:/铭肽-PRO/utide-crm-tools/bridge-routing.mjs#L13-L47)），两者都不来自模型参数。

## 3. 工具 → 路由映射

6 个工具的定义集中在 [src/index.ts](file:///d:/铭肽-PRO/utide-crm-tools/src/index.ts#L184-L191)，与后端路由是一一对应的：

| 工具 | 方法 | 路径 | 作用 |
| --- | --- | --- | --- |
| `utide_search_customers` | GET | `/api/customers/search` | 搜索原 CRM 客户，按当前发送人权限过滤 |
| `utide_search_contacts` | GET | `/api/contacts/search` | 搜索联系人，按关联客户归属过滤 |
| `utide_search_ai_customers` | GET | `/api/ai-customers/search` | 搜索独立 AI 客户池 |
| `utide_sales_intake` | POST | `/api/sales-intake` | 录入客户/联系人/活动/商机 |
| `utide_agent_command` | POST | `/api/agent/chat` | 命令网关：邮箱、线索、批量、调查 |
| `utide_search_intelligence` | GET | `/api/intelligence/search` | 搜索内部市场情报库 |

## 4. 通用传输与认证

### 4.1 只对 `/api/` 生效的中间件

[app/api.py](file:///d:/铭肽-PRO/app/api.py#L21-L56) 的 `enforce_identity` 中间件**只拦截 `path` 以 `/api/` 开头的请求**：

- `/health`、`/agent` 无需认证
- 其余全部先过认证，再进路由
- `POST`/`PUT`/`PATCH` 会在中间件里先读一遍 body（上限 12MB）用于验签，然后回放给 FastAPI

### 4.2 请求头

[app/access_control.py](file:///d:/铭肽-PRO/app/access_control.py#L106-L160) 的 `authenticate`：

| 头 | 含义 | 约束 |
| --- | --- | --- |
| `x-utide-actor` | 可信发送人 ID | 非空，≤128 字符 |
| `x-utide-timestamp` | Unix 秒 | 与本机时间差 ≤60 秒 |
| `x-utide-nonce` | 一次性随机串 | 长度必须为 32，且全部为字母数字 |
| `x-utide-chat` | 会话类型 | 必须为 `single`，否则 403「客户及邮箱数据仅限机器人私聊访问」 |
| `x-utide-signature` | HMAC-SHA256 十六进制 | 见下 |
| `x-utide-grant` | 通道签发的保存授权（可选） | 见 §4.4 |

### 4.3 签名规范

被签名的规范串（换行分隔，7 段）：

```
timestamp
nonce
METHOD
path[?query]
actor
chat
sha256(body).hexdigest()
```

HMAC-SHA256，密钥为 `bridge.key` 原始字节，结果十六进制与 `x-utide-signature` 做 `compare_digest`。签名在 [src/index.ts](file:///d:/铭肽-PRO/utide-crm-tools/src/index.ts#L47-L53) 生成，在 [app/access_control.py](file:///d:/铭肽-PRO/app/access_control.py#L130-L134) 校验。

> 注意：GET 请求的 `path` **包含 query 串**，所以参数顺序会影响签名。

### 4.4 可信来源与防重放

| 机制 | 实现位置 | 说明 |
| --- | --- | --- |
| 来源 IP 白名单 | `trusted_bridge_peer` | 环境变量 `UTIDE_TRUSTED_BRIDGE_NETWORKS`，默认 `127.0.0.1/32,::1/128`；配置值必须落在私有网段内，否则一律拒绝 |
| 转发头 | 同上 | **从不**用 `X-Forwarded-For` 建立信任 |
| nonce 唯一 | `access_request_nonces` 表 | 先清过期行，再 `INSERT ... ON CONFLICT DO NOTHING RETURNING`；返回空即 401「身份凭证已使用」。靠数据库唯一约束跨进程/重启生效 |
| 时间窗 | 60 秒 | `abs(now - timestamp) > 60` → 401「身份凭证已过期」 |

### 4.5 身份注入与禁止透传

- `request.state.principal` 由 `load_principal(actor)` 构造，来自 `agent_users` + `user_resource_permissions` 两张表
- `UTIDE_BRIDGE_ACTOR_MAP_JSON` 可把传输 ID 映射为已有 CRM 身份；配置非法直接 503
- **身份字段在两层被拒**：
  - 后端 [reject_identity_parameters](file:///d:/铭肽-PRO/app/access_control.py#L163-L175)：递归扫描 query 与 body，命中即 403
  - 插件 [src/index.ts](file:///d:/铭肽-PRO/utide-crm-tools/src/index.ts#L21-L37)：模型传入即报错

禁止字段全集：

```
actor, actor_userid, user_id, userid, wecom_userid, sender_userid,
salesperson_id, salesperson_userid, salesperson_name, salesperson,
owner, owner_id, owner_userid, outreach_owner_userid,
grant, save_grant, auto_save, autosave, authorized, authorization,
confirmation_override, skip_confirm, skip_confirmation,
trust, trusted, task_token, task_scope, no_save, intent
```

后 11 个由插件侧拒绝：**授权只能由通道签发，模型不得声明**。

### 4.6 保存授权 grant（`x-utide-grant`）

由通道侧签发、后端校验，实现在 [app/mail/auto_save.py](file:///d:/铭肽-PRO/app/mail/auto_save.py)。

令牌格式：

```
v1.<base64url(payload)>.<base64url(hmac_sha256(bridge_key, "utide-save-grant-v1\n" + payload))>
```

payload 必需字段：

| 字段 | 约束 |
| --- | --- |
| `v` | 必须为 `1` |
| `actor` | 必须等于已验签的 `x-utide-actor` |
| `intent` | 只能为 `save` 或 `no_save` |
| `iat` / `exp` | 毫秒；`exp - iat ≤ 3600000`，且 `exp > iat` |
| `session` / `task` / `jti` | 非空字符串，≤512 字符 |

校验**永不抛异常**：任何不合法（格式、签名、actor 不匹配、过期、时钟偏移 >60 秒）都返回 `None`，含义是「退回预览 + 确认流程」，**不是「照样保存」**。

grant 对 `/api/agent/chat` 的实际影响（[app/api.py](file:///d:/铭肽-PRO/app/api.py#L142-L152)）：

| grant | `mail_action.action` | 走哪条路径 |
| --- | --- | --- |
| `intent=save` | `draft` | `save_reviewed` → 直接保存草稿，不返回确认令牌 |
| `intent=no_save` | `draft` | `preview_only` → 只返回正文，不落库、不发令牌 |
| 无 grant | `draft` | `propose` → 返回 `confirmation_token`（`mp.` 开头） |

### 4.7 请求体限制

| 位置 | 上限 | 超限响应 |
| --- | --- | --- |
| 中间件验签 | 12MB | 413「请求过大」 |
| `/api/agent/mail-batches/upload` | 12MB | 413「文件过大」 |
| `/api/agent/exhibitors/upload` | 12MB | 413「文件过大」（业务层提示 8MB 以内） |
| `setup_api` 的 `save` | 24KB | 400「请求过大」 |
| 插件 HTTP 超时 | 60 秒 | — |

## 5. HTTP 端点清单

### 5.1 无需认证

| 方法 | 路径 | 返回 |
| --- | --- | --- |
| GET | `/health` | `{"status":"ok","service":"utide-crm-api"}` |
| GET | `/agent` | 静态 HTML 提示页（引导去企业微信私聊） |

### 5.2 CRM 查询

**GET `/api/customers/search`**

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `q` | string | 是 | 客户名模糊匹配 |
| `limit` | int | 否 | 默认 10，服务端钳制到 1–20 |

权限：`principal.scope('crm','read')`。返回：

```json
{"results":[{"id":1,"db_customer_code":"DBCUST-000001","customer_name":"…","customer_type":"…","country_region":"…","state":"…","city":"…","source":"…","status":"…","customer_rating":"…","salesperson_userid":"…","salesperson_name":"…","wecom_record_id":"…"}],"count":1}
```

`q` 为空串时直接返回 `{"results":[],"count":0}`，不查库。排序规则：完全同名优先，其次按名称。

**GET `/api/contacts/search`**

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `q` | string | 是 | 联系人模糊匹配 |
| `customer_name` | string | 否 | 追加客户名过滤 |
| `limit` | int | 否 | 默认 10，钳制 1–20 |

权限：`scope('crm','read')`。返回字段含 `id`、`db_contact_code`、`contact_name`、`position`、`department`、`email`、`phone`、`whatsapp`、`linkedin_url`、`preferred_contact_channel`、`status`、`salesperson_userid`、`salesperson_name`、`customer_id`、`customer_name`。

**GET `/api/ai-customers/search`**

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `q` | string | 否 | 默认空串，公司名 ILIKE |
| `limit` | int | 否 | 默认 20，钳制 1–50 |

权限：`scope('ai_crm','read')`。数据源 `lead_screening_results`，返回 `screening_id`、`company_name`、`ai_lead_tier`、`contact_name`、`contact_email`、`outreach_owner_userid`。

**GET `/api/intelligence/search`**

| 参数 | 类型 | 必填 |
| --- | --- | --- |
| `product_name` | string | 否 |
| `company_name` | string | 否 |
| `signal_category` | string | 否 |
| `signal_source` | string | 否 |
| `jurisdiction` | string | 否 |
| `limit` | int | 否，默认 10，钳制 1–50 |

权限：`principal.require('intelligence','read')`。空串会被转成 `None` 传给查询。

### 5.3 CRM 写入

**POST `/api/sales-intake`**

权限：`principal.scope('crm','write')`；命中已有客户时逐条 `require('crm','write', owner)`。

`actor` 字段**会被服务端覆盖**（[app/api.py](file:///d:/铭肽-PRO/app/api.py#L592-L596)）：

```python
data.actor = ActorInput(wecom_userid=principal.salesperson_id or principal.userid,
                        display_name=principal.display_name)
data.activity.salesperson = principal.display_name
```

请求体（`SalesIntake`）：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `customer` | 是 | `customer_name` 必填；可选 `customer_type`、`country_region`、`source` |
| `contact` | 否 | `contact_name` 必填；可选 `position`、`department`、`email`、`phone` |
| `activity` | 是 | `raw_text` 必填；另有约 30 个可选字段（活动类型、报价、竞品、下一步、失效原因等） |
| `opportunity` | 否 | `should_create_or_update` 默认 `false`；其余为商机属性 |
| `actor` | 否 | **客户端传了也会被覆盖** |

返回：

```json
{"status":"success",
 "customer":{"id":1,"created":true},
 "contact":{"id":2,"created":true},
 "opportunity":{"id":3,"created":true},
 "activity":{"id":4,"created":true}}
```

未传 `contact` / `opportunity` 时对应键为 `null`。异常统一 500「操作失败，请联系管理员」。

### 5.4 文件上传

**POST `/api/agent/mail-batches/upload`**

权限：`BatchService.authorize(principal, True)`（内部还会校验邮箱白名单与端口权限）。

请求体只允许 `filename`、`content`、`sheet`、`preflight` 四个键，多一个即 400「上传字段无效」。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `filename` | string | 必填，xlsx 文件名 |
| `content` | string | 必填，**base64**（严格解码，非法字符直接失败） |
| `sheet` | string | 可选，≤100 字符 |
| `preflight` | bool | `true` 时只做权限探测，返回 `{"ok":true}`，不解析文件 |

成功返回：`batch_id`、`counts`、`intake_summary`、`crm_checked`、`fuzzy_checked`、`message`。

**POST `/api/agent/exhibitors/upload`**

权限：`principal.require('ai_crm','write')`，且必须是启用状态的管理员账号。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `filename` | string | 必填 |
| `content` | string | 必填，base64 |
| `preflight` | bool | `true` 时返回 `{"ok":true}` |

成功返回 `{"message":"已接收 N 条，精确去重后 M 家。…"}`。任何异常统一 400「文件读取失败：请使用8MB以内含公司名称列的xlsx名单」。

### 5.5 命令网关

**POST `/api/agent/chat`** — 见 §6。

### 5.6 已停用

**`app/mail/setup_api.py`** 整个服务已停用：[中间件](file:///d:/铭肽-PRO/app/mail/setup_api.py#L25-L27) 对所有请求返回 **410**「网页绑定已停用，请联系管理员在服务器终端绑定邮箱」。源码里保留的 `/`、`/{operation}` 路由不再可达，且该 FastAPI 实例已关闭 `docs_url` / `redoc_url` / `openapi_url`。

## 6. `/api/agent/chat` 命令网关

### 6.1 顶层字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `message` | string | 自由文本，默认 `""` |
| `confirmation_token` | string | 确认令牌，前缀决定归属 |
| `mail_action` | object | 单封邮件动作，§6.3 |
| `mail_batch_action` | object | 批量邮件动作，§6.4 |
| `lead_action` | object | 线索动作，§6.6 |
| `research_action` | object | 调查动作，§6.5 |
| `actor_userid` | string | **服务端覆盖**为 `principal.userid`，客户端传值无意义 |
| `chat_type` | string | **服务端覆盖**为 `single` |

### 6.2 分派顺序（源码真实顺序）

```
1. 四类 action 计数 + 互斥校验
2. research_action           → company_start/company_status 走 company_research，其余走 mail.research
3. mail_batch_action 或 mb.  → BatchService
4. lead_action 或 lc.        → LeadService
5. mail_action 或 mp.        → PilotService
6. 邮箱关键词（我的邮箱/邮箱状态/查看我的邮件/同步我的邮箱）
7. 群聊 + 参展商/名单        → forbidden
8. 邮箱配置关键词             → 配置引导
9. 含「授权码」「密码」       → blocked
10. 其余                     → local_agent.handle 自由文本
```

> 已发现的死分支：第 7 步的条件 `data.chat_type == 'group'` 永远不会成立 —— `chat_type` 在进入分派前已被强制写为 `'single'`（[app/api.py](file:///d:/铭肽-PRO/app/api.py#L89)），且中间件已用 `x-utide-chat` 在更外层拦掉非私聊请求。该分支保留但不可达，排查时不要据此判断群聊行为。

### 6.3 互斥规则

任一动作与自由文本、确认令牌**必须分开提交**（[app/api.py](file:///d:/铭肽-PRO/app/api.py#L90-L92)）：

```python
actions = sum(v is not None for v in (data.mail_action, data.lead_action,
                                     data.mail_batch_action, data.research_action))
if actions > 1 or (actions and (data.confirmation_token or data.message.strip())):
    return {'type':'error','message':'…必须分开提交。'}
```

即：

- 四类 action 同时最多出现一个
- 有 action 时，`message` 必须为空、`confirmation_token` 必须为空
- 有 `confirmation_token` 时，不能同时改内容 —— 「修改后需要重新审核」

### 6.4 `mail_action`

模型定义见 [app/mail/pilot.py](file:///d:/铭肽-PRO/app/mail/pilot.py#L34-L48)，`extra='forbid'`。

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `action` | enum | `status` / `sync` / `list` / `read` / `draft_read` / `draft` / `cancel` |
| `target_kind` | enum | `lead` / `customer` / `business_lead` |
| `target_id` | int | ≥1；与 `target_kind` 必须同时给或同时不给 |
| `message_id` | int | ≥1，`read` 必填 |
| `reply_id` | int | ≥1，回复真实来信时使用 |
| `edit_id` | UUID | 修改已保存草稿时必填 |
| `revision` | string | ≤4096，仅用于指定原稿的修改 |
| `to` | string | ≤320，可为空（保存后补齐）；非空时必须匹配单邮箱正则 |
| `subject` | string | ≤300，非空 |
| `body` | string | ≤30000，非空 |
| `company_name` | string | ≤255 |
| `days` | int | 0–36500，默认 30 |
| `before_id` | int | ≥0，`list` 翻页游标 |

各 action 行为：

| action | 权限 | 行为 | 返回 `type` |
| --- | --- | --- | --- |
| `status` | read | 邮箱同步与草稿状态 | `result` |
| `sync` | read | 触发同步；本次不导入历史 | `result` |
| `list` | read | 最多 20 条，`before_id` 翻页 | `result` |
| `read` | read | 单封详情；`direction=sent` 时附带 `reply_evidence` | `result` |
| `draft_read` | read | 读本人当前草稿 + 签发 `revision` | `result` |
| `draft` | write | 无 grant 时生成待确认提案 | `confirmation` 或 `result` |
| `cancel` | write | 撤销尚未执行的待确认操作 | `result` |

`draft` 的目标校验（`validate_target`）:

- 不关联 CRM：收件人可空；带 `reply_id` 时收件人必须等于真实来信发件人，并自动带 `in_reply_to` / `references`
- 关联 CRM：收件人必须是该目标已登记联系人；已转客户的线索拒绝；已禁止触达的拒绝；已触达但未带 `reply_id` 的拒绝

### 6.5 `mail_batch_action`

模型定义见 [app/mail/batch.py](file:///d:/铭肽-PRO/app/mail/batch.py#L33-L45)，`extra='forbid'`。

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `action` | enum | `status` / `generate` / `edit` / `exclude` / `review` / `resume` |
| `batch_id` | string | 1–36 字符，全部动作必填 |
| `item_ids` | int[] | ≤100，`generate` 使用 |
| `items` | object[] | ≤10，`review` 使用，元素为 `{id, version}` |
| `item_id` | int | ≥1 |
| `version` | int | ≥1，`edit` / `exclude` 必填 |
| `subject` | string | ≤300 |
| `body` | string | ≤30000 |
| `revision` | string | ≤4096，冲突后下一轮提交 |
| `offset` | int | ≥0 |
| `limit` | int | 1–10，默认 5 |

每个 action 的**允许字段白名单**（多传即「批次动作与字段不一致」）：

| action | 允许字段 |
| --- | --- |
| `status` | `action`, `batch_id`, `offset`, `limit` |
| `generate` | `action`, `batch_id`, `item_ids` |
| `edit` | `action`, `batch_id`, `item_id`, `version`, `subject`, `body`, `revision` |
| `exclude` | `action`, `batch_id`, `item_id`, `version` |
| `review` | `action`, `batch_id`, `items` |
| `resume` | `action`, `batch_id` |

行为要点：

- `status` 是唯一只读动作，不需要写权限
- `generate` / `edit` / `exclude` / `review` / `resume` 都在批级 advisory lock 内执行
- `generate` 不能对 `saving` 状态的批次执行；`item_ids` 必须不重复且都属于该批次
- `edit` / `exclude` 仅作用于已生成建议；行已关联草稿且状态为 `missing` / `ambiguous` / `creating` / `outcome_unknown` 时直接停止
- `resume` 仅恢复中断的 `saving` 批次，已创建或结果不明的草稿不重复保存

### 6.6 `research_action`

两套模型共用一个字段名，按 `action` 分流。

**邮件名单调查**（[app/mail/research.py](file:///d:/铭肽-PRO/app/mail/research.py#L25-L33)）：

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `action` | enum | `search` / `fetch` / `summary` / `batch_start` / `batch_status` |
| `batch_id` | UUID | 必填 |
| `item_id` | int | ≥1，前三个动作必填 |
| `query` | string | ≤1000，仅 `search` |
| `url` | string | ≤2000，仅 `fetch` |
| `offset` | int | ≥0 |
| `limit` | int | 1–5，默认 5 |

字段互斥：`search` 不能带 `url`；`fetch` 不能带 `query`；`summary` 两者都不能带。另外每个 action 有字段白名单，多传即「调查动作字段不匹配」。

**公司背景调查**（[app/company_research.py](file:///d:/铭肽-PRO/app/company_research.py#L22-L45)）：

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `action` | enum | `company_start` / `company_status` |
| `companies` | object[] | ≤100，元素为 `{company_name ≤255, website ≤2000}`，两者至少一项非空 |
| `job_id` | UUID | `company_status` 使用 |
| `offset` | int | ≥0 |
| `limit` | int | 1–5，默认 5 |

`website` 会被规范化为完整 URL；必须是 http/https、有 hostname、不含用户名密码。

### 6.7 `lead_action`

模型定义见 [app/leads/service.py](file:///d:/铭肽-PRO/app/leads/service.py#L14-L25)。

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `action` | enum | `search` / `ensure` / `convert` |
| `q` | string | ≤200，仅 `search` |
| `lead_id` | int | ≥1，仅 `convert` |
| `company_name` | string | ≤255 |
| `contact_name` | string | ≤255 |
| `email` | string | ≤255 |
| `website` | string | ≤1000 |
| `source` | string | ≤2000 |
| `reason` | string | ≤2000，仅 `convert` |

权限：必须已配置 CRM 销售身份（`p.salesperson_id` 非空），否则 403「尚未配置CRM销售身份」；再按 action 要求对应 scope。

`ensure` 的强校验：公司名、来源、合法联系人邮箱三项缺一不可；官网必须是 http/https 且 hostname 为域名（IP 被拒）。

### 6.8 确认令牌

| 前缀 | 归属 | 签发位置 |
| --- | --- | --- |
| `mp.` | 单封邮件草稿 | [app/mail/pilot.py](file:///d:/铭肽-PRO/app/mail/pilot.py#L298) |
| `mb.` | 批量草稿审核 | [app/mail/batch.py](file:///d:/铭肽-PRO/app/mail/batch.py#L268) |
| `lc.` | 线索转客户 | [app/leads/service.py](file:///d:/铭肽-PRO/app/leads/service.py#L88) |

三种令牌默认都是 10 分钟有效（`mp.` / `mb.` 返回 `expires_in_minutes: 10`，`lc.` 在提示文案中写明）。提交确认时不能再带 `message` 或任何 action。

插件侧还会校验令牌格式（[src/index.ts](file:///d:/铭肽-PRO/utide-crm-tools/src/index.ts#L26-L30)）：非空、≤256、无首尾空格、不含 `***` / `redact` / `masked` / `hidden` / `脱敏` / `隐藏` 等脱敏痕迹，否则直接返回 `invalid_confirmation_format`，不提交。

## 7. 权限模型

`Principal` 由两张表组装（[app/access_control.py](file:///d:/铭肽-PRO/app/access_control.py#L52-L90)）：

```python
userid          = agent_users.wecom_userid
salesperson_id  = agent_users.crm_salesperson_userid
display_name    = agent_users.display_name
permissions     = frozenset((resource, scope) from user_resource_permissions)
```

判定规则：

| 方法 | 语义 |
| --- | --- |
| `all(resource, action)` | 持 `(resource,'admin')` 或 `(resource, action+'_all')` |
| `require(...)` | 全量权限通过；或有 `_own` 且 owner 匹配（`crm` 比 `salesperson_id`，其余比 `userid`）；否则 403 |
| `scope(...)` | 有全量权限返回 `None`（不过滤）；有 `_own` 返回 owner；否则 403 |

各端点要求：

| 端点 | 要求 |
| --- | --- |
| `/api/customers/search`、`/api/contacts/search` | `crm` / `read` |
| `/api/ai-customers/search` | `ai_crm` / `read` |
| `/api/intelligence/search` | `intelligence` / `read` |
| `/api/sales-intake` | `crm` / `write` |
| `/api/agent/exhibitors/upload` | `ai_crm` / `write` + 启用管理员 |
| `/api/agent/mail-batches/upload` | 邮箱白名单 + 写权限 |
| `/api/agent/chat` | 按内部分支各自校验 |

审计：中间件在 `finally` 中写 `resource_access_audit`（actor、path、method、状态码、request_id），**不记录 body、邮件内容、凭据或签名**。

## 8. 错误码

### 8.1 HTTP 状态码

| 码 | 触发条件 |
| --- | --- |
| 400 | 无效 JSON；上传字段非法；文件解析失败 |
| 401 | 非可信来源；缺 actor；nonce 格式错；时间戳过期；签名错误；nonce 已使用 |
| 403 | 身份参数透传；无资源权限；群聊访问客户/邮箱数据；账号未授权或停用 |
| 410 | 邮箱网页绑定已停用 |
| 413 | 请求体或文件过大 |
| 500 | 未分类异常（统一「操作失败，请联系管理员」） |
| 503 | 权限服务不可用；`UTIDE_BRIDGE_ACTOR_MAP_JSON` 配置非法；调查库未迁移 |

> 业务层大量错误**不用 HTTP 错误码**，而是返回 `200 + {"type":"error"}`。下游必须读 `type`，不能只看状态码。

### 8.2 业务错误结构

```json
{"type":"error","state":"failed","error_code":"...","retryable":false,
 "allow_create_fallback":false,"message":"..."}
```

`type` 取值：`result` / `confirmation` / `error` / `forbidden` / `blocked`。

### 8.3 草稿冲突码

`error_code` 全集（`DraftConflict`）：

| error_code | 含义 |
| --- | --- |
| `draft_not_editable` | 原草稿已替换或不可编辑 |
| `draft_not_found` | 找不到对应草稿 |
| `draft_ambiguous` | 存在多个候选，无法唯一定位 |
| `draft_version_changed` | 版本凭证过期或位置变化 |
| `draft_content_changed` | 读取后内容又变化 |
| `draft_merge_conflict` | 合并处冲突，需用户只确认冲突字段 |
| `draft_merge_unsupported` | 格式/身份/HTML 超出安全合并范围 |
| `draft_replace_unsupported` | 服务器不支持安全替换 |
| `draft_read_failed` | 草稿候选核对失败 |
| `draft_lookup_failed` | 草稿查询失败 |
| `draft_lookup_limit` | 候选过多（>50） |
| `draft_folder_unavailable` | 草稿箱不可读 |
| `draft_recovery_unsupported` | 有同主题候选但原文未通过核验 |

`draft_ambiguous` 等会额外返回 `matching_drafts` 数组。

### 8.4 其他固定码

| 码 | 来源 |
| --- | --- |
| `research_schema_missing` | 公司调查表未迁移（503） |
| `invalid_confirmation_format` | 插件侧令牌格式校验失败 |
| `turn_stopped` | 本轮草稿写入已失败，后续写入全部停止（`allow_create_fallback=false`） |

## 9. 插件侧的行为约束（调用方须知）

| 约束 | 说明 |
| --- | --- |
| 只接受企业微信私聊 | agent 必须是 `wecom-crm`（或用 `accountRoutes` 映射的 agent），channel 必须是 `wecom`，sessionKey 必须匹配 `agent:<agentId>:wecom[:<account>]:direct:<actor 小写>` |
| 工具不读本地文件 | 附件由可信通道上传，插件不读取任意路径 |
| 失败不泄露内部信息 | 异常时不回传传输头、文件路径或密钥 |
| 轮次熔断 | `edit` 类操作失败会记录并阻止本轮后续写入（`turn-guard.mjs`） |
| 研究工具兜底 | 配了 `batchResearchGuardAgents` 时，受管 agent 的原生 `exec` / `browser` / `web_fetch` / `web_search` / `nodes` 会被替换为受控业务入口 |

## 10. 维护说明

| 改动类型 | 需要同步的位置 |
| --- | --- |
| 新增工具 | `utide-crm-tools/src/index.ts` 的 `definitions` + 后端路由 + 本文 §3、§5 |
| 新增 action | 对应服务的 pydantic `Literal` + 字段白名单 + 本文 §6 |
| 新增确认前缀 | `app/api.py` 分派条件 + 各服务签发逻辑 + 本文 §6.8 |
| 改认证头 | `app/access_control.py` + `src/index.ts` 的 `signedHeaders` + 本文 §4 |
| 改 grant 声明 | `app/mail/auto_save.py` + `utide-crm-tools/save-grant.mjs` + 本文 §4.6 |

测试入口：`utide-crm-tools/src/index.test.ts`（vitest）覆盖插件侧；后端相关用例集中在 `tests/`：`test_access_api_postgres.py`（认证）、`test_bridge_transport.py`（签名传输）、`test_mail_pilot_api.py` / `test_mail_batch_api.py` / `test_sales_leads_api.py` / `test_company_research_api.py`（各 action 协议）、`test_mail_auto_save.py`（grant 授权）。
