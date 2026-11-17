# 项目运行核心文件精读

## 后续契约盘点原则

| 约束 | 生效层 | 盘点时核对 |
|---|---|---|
| 身份、权限、凭据隔离 | 后端、工具网关与沙箱 | 即使模型传错参数或 Planner 选错动作，执行仍会被拒绝。 |
| 参数、结果和状态字段 | 插件边界的运行时校验 | 清单和类型描述契约，运行时校验负责执行。区分预览、保存、同步和外部接受。 |
| 必须先取得的事实 | Planner 的依赖图及执行端守卫 | 仅对确属硬前置的步骤建立依赖。写入前仍核验事实是否过期、是否属于当前用户和对象。 |
| 场景偏好、话术和表达 | Skill 与 prompt | 按任务加载，以样例评估清晰度和效果。遇到新例外先判断属于哪一层。 |

先做 PluginRSI，再评估 HarnessRSI。插件侧核验参数、结果和拒绝原因能否稳定复现。Harness 侧再核验跨步骤的依赖、失败恢复和副作用是否正确。约束可以独立记录和版本化，是否需要独立插件取决于其复用范围。

约束评估可记录稳定规则编号、版本、生效层、触发及拒绝原因、耗时和可取得的 token 用量。真实拦截和误拒需要样本复核。没有触发记录的规则列为复查候选，安全与权限守卫还须依据威胁场景及回归证据评估。Trace 只保留必要元数据，避免记录凭证与正文。

现有例子：`crm-review.mjs` 的审核匹配是执行守卫；`app/document_files.py` 的 `verify` 只能证明原文匹配；`app/mail/sending.py` 的 SMTP 接受和结果不明是不同状态。盘点时分别记录约束目前写在哪一层、实际由哪一层执行。

## 第一组 企微入口与插件

以下按项目地图第一组的 **10 个文件**整理。行号对应本轮读取的本地源码。只读检查，未修改文件。

## 1. `modules/wecom_entry/runtime/entry.mjs`

[源码](D:/铭肽-PRO/modules/wecom_entry/runtime/entry.mjs)

- **定义**：`CAPABILITIES`、`PAIRING_HINT`、`CONTROL`、`isEntryTurn`、`entryRoute`、`classifyEntry`、`handleWelcome`、`batchContext`、`TASK_SESSIONS`、`TASK_SESSION_TTL_MS`、`currentTaskId`、`noteUserMessage`、`applyTaskContext`、`createAttachmentIntake`、`attachmentIntake`。
- **消费**：企微入站帧、发送者、账号、会话与 Agent 路由、原始文字、附件登记结果、可信续办数据、桥接配置和授权记录。
- **生产**：固定答复、路由、任务编号、给模型的附件上下文及授权记录。附件关联保存在进程内 `Map`。授权分支可读取、撤销或写入授权文件。
- **分支**：
  - `isEntryTurn` 只认可指定 Agent 的私聊。`entryRoute` 遇到没有发送者或群聊返回空。
  - `classifyEntry` 跳过媒体和事件。完整问句匹配问候、帮助、发送能力、权限、记忆、转客户、绑定、隐私、内部配置、天气或健身等固定类别时返回对应答复。其他文字继续交给 Agent。
  - `handleWelcome` 不发欢迎消息。`batchContext` 按 `file_id` 或批次信息构造不同上下文。
  - 新附件切换任务。原始消息、可信续办、短选择回复和已有授权证明影响当前任务及邮件意图。新任务、附件或自动续办触发授权边界。缺少可信密钥时不签发授权。
  - 附件登记失败返回失败提示。同条有要求则直接关联。仅上传则等待要求。取消或新任务清理关联。对最近附件的明确肯定或否定决定续接或停止。控制词、带媒体消息、明确批次编号和无附件指向的文字走各自分支。模糊引用没有近期对象时要求重新指定。
- **顺序约束与前置假设原文**：
  - 第 2 行：`Fixed replies run only after native DM authorization. No model or new credentials.`
  - 第 48–49 行：`Task identity and draft-saving authorization are established here, from the user's own` / `inbound message, before any model rewriting. Model arguments never set or reset them.`
  - 第 56 行：`A new attachment is a new task and must not inherit the previous company or batch.`
  - 第 135 行：`Without a trusted key no grant is issued; the backend then keeps the preview flow.`

## 2. `modules/wecom_entry/runtime/conversation-channel.mjs`

[源码](D:/铭肽-PRO/modules/wecom_entry/runtime/conversation-channel.mjs)

- **定义**：`store`、`who`、`enabled`、`confirmCRMReview`、`conversationInput`、`conversationFinished`、`conversationLifecycle`。内部函数有 `submit`、`tick`，生命周期对象提供 `connected`、`disconnected`、`tick`。
- **消费**：可信入站事件、路由、卡片动作、文本、附件列表、会话存储、桥接密钥、CRM 预览签名记录，以及后端返回的状态和对象。
- **生产**：企微回复或卡片更新、会话状态变更、Agent 续办上下文、签名的 CRM 确认请求和后台续办计时器。业务写入由所调用的 CRM API 执行。
- **分支**：
  - 非目标私聊跳过。续办的 Agent 或会话与预期不同则报错。
  - 优先使用已有续办数据，其次处理 `ucr:` 卡片动作，否则交给文字回答解析。翻页、普通回复和被消费的业务动作分别返回。适用时尝试把原卡片更新为已处理，更新失败不重放动作。
  - 已回答的人工 CRM 审核进入可信确认。自动续办、不属于 CRM 审核或未进入 `answered` 则不执行这一步。缺凭证、签名范围不符或批次标识格式异常时停止提交。
  - `ci.` 凭证走单条确认；批次凭证走批次接口。明确选择包含无联系人行时才带对应参数。批次有剩余时尝试续办，续办失败或结果没有进展则停止。
  - 回执按批次结果、`pg_saved`、旧版顶层 `customer_id`、明确拒绝和结果不明分别输出。业务编号有值时优先显示，归属回执有新负责人时追加显示。
  - 未被确认或查询分支消费的续办文字可进入模型。生命周期仅在连接可用时扫描到期问题，使用队列去重，断线停止计时。
- **顺序约束与前置假设原文**：
  - 第 103–104 行：`Authorization was already durably claimed. Cosmetic update failure must` / `not replay the callback or create a second approval.`
  - 第 109 行：`Early replies are still human turns and must revoke previous authority.`
  - 第 149–150 行：`Use the bot's existing authenticated connection and existing chat queue.` / `No model process remains running during the wait; due events claim inside the queue.`

## 3. `modules/wecom_entry/runtime/attachment-order.mjs`

[源码](D:/铭肽-PRO/modules/wecom_entry/runtime/attachment-order.mjs)

- **定义**：`reference`、`reset`、`keyOf`、`AttachmentOrder`、`attachmentOrder`。类方法为 `constructor`、`prune`、`receive`、`ready`。
- **消费**：`account`、`agent`、`actor`、`session`、`event`、`text`、`hasFile`、`fileCount`、`explicitReference`、`notify`，以及登记完成时的 `file` 或 `error`。构造参数为 `now`、`ttlMs`、`max`。
- **生产**：进程内等待和去重记录，返回 `hold`、`duplicate`、`bound`、`skip`、`waiting`、`text` 或 `reply`。超时可调用 `notify`。
- **分支**：身份或事件信息缺失则暂停；明确引用走旁路；重复事件和队列满分别拦截；重置词清理等待项；普通文字继续通过。文件先到则登记候选，文字先到则暂存要求。多个候选、重复要求或文件和文字要求不一致时停止自动关联。登记失败或事件不匹配时跳过。唯一文件与要求都齐备时返回本次要求并删除等待状态。
- **顺序约束与前置假设原文**：
  - 第 1 行：`Bounded process-local coordination AFTER native access checks, BEFORE download.`
  - 第 2 行：`No file paths, credentials, or model-created identifiers enter this registry.`

## 4. `utide-crm-tools/src/index.ts`

[源码](D:/铭肽-PRO/utide-crm-tools/src/index.ts)

- **定义**：
  - 函数：`paginateText`、`previewValue`、`prettyPreview`、`validConfirmation`、`rejectIdentity`、`sender`、`signedHeaders`、`factory`。
  - 结构与常量：`PREVIEW_LABELS`、`PREVIEW_SECTIONS`、`configSchema`、`forbidden`、`search`、`customerSearch`、`mailAction`、`leadAction`、`batchAction`、`researchCitation`、`researchAssessment`、`chat`、`intake`、`independentIntake`、`crmBatchPreview`、`crmBatchAction`、`identityReview`、`intakeConfirmation`、`intelligence`、`fileAction`、`definitions`、`entry`、`registerTools`。
  - 工具覆盖文件读取、客户与联系人查询、候选客户查询、情报查询、Agent 命令、单条录入预览和确认、批次预览和动作，以及主体核实。旧销售录入工具仍有注册入口。
- **消费**：工具名和模型参数、OpenClaw 可信工具上下文、插件配置、当前会话、签名凭证、草稿和发送授权、后端响应。工具描述还向模型提供任务顺序和动作选择规则。
- **生产**：注册工具及参数 schema、签名 API 请求、工具回执、CRM 确认问题与卡片资料、审核证明和续办状态。旧录入工具返回迁移提示。
- **分支**：
  - 参数递归检查身份或授权字段。按 Agent、通道、账号及会话选取后端。确认凭证格式不合格时停止。
  - `question_action` 和 `display_action` 进入本地会话处理。已有待答问题时约束后续工具调用。批次预览生成与本次内容绑定的请求键。
  - 自动续办禁止若干写入与发送动作。CRM 确认目标要匹配已展示范围及用户回答。普通确认和明确包含无联系人行生成不同请求参数。
  - GET 将参数放查询字符串，其他请求按请求体签名。依动作分别读取草稿、清理、单发、批发、上下文等授权。
  - 后端返回 CRM 预览时建立待确认问题及签名证明；确认成功后更新证明。邮件预览、发送审核、批次状态、调查状态和草稿冲突分别有状态记录或专用回执。
  - **模型参与**：模型选择工具、动作与参数，也可提出结构化问题和展示内容。权限、已答选项、批次范围与签名判断由代码执行。
- **顺序约束与前置假设原文**：
  - 第 116 行：`调用成功立即结束本轮，问题由通道发送；后续编号/文字在同任务续接。`
  - 第 118 行：`先preview(draft_id)内部读取本人当前草稿，再send(send_id)`
  - 第 120 行：`已保存批次条目用mail_batch_action.edit续改原稿，带status返回的有效version；冲突下一轮提交revision。`
  - 第 416 行：`CRM管理员改派已有客户时，只传customer_id和新销售的owner_salesperson_id，等待本人确认。`

## 5. `utide-crm-tools/openclaw.plugin.json`

[源码](D:/铭肽-PRO/utide-crm-tools/openclaw.plugin.json)

- **定义**：`id`、`name`、`description`、`version`、`configSchema`、`activation`、`contracts`、`toolMetadata`。
  - 配置项：`apiOrigin`、`bridgeKeyPath`、`accountRoutes`、`batchResearchGuardAgents`。每条账号路由包含 `agentId`、`apiOrigin`、`bridgeKeyPath`。
  - 声明工具：`utide_read_file`、`utide_search_customers`、`utide_search_contacts`、`utide_search_ai_customers`、`utide_sales_intake`、`utide_agent_command`、`utide_search_intelligence`、`utide_crm_intake_preview`、`utide_crm_intake_confirm`、`utide_crm_batch_preview`、`utide_crm_batch_action`。各工具元数据列出 `coding`、`full`。
- **消费**：由 OpenClaw 加载，配置 schema 接收插件配置。
- **生产**：插件标识、版本、启动声明、工具契约及工具 profile 元数据。
- **分支**：无执行代码。schema 对配置字段类型、路由必填字段及额外字段进行限制。`apiOrigin` 有声明默认值。
- **顺序约束与前置假设原文**：
  - 第 25–29 行：`"required": [`，依次列出 `"agentId"`、`"apiOrigin"`、`"bridgeKeyPath"`。
  - 启动声明：`"onStartup": true`。

## 6. `utide-crm-tools/bridge-routing.mjs`

[源码](D:/铭肽-PRO/utide-crm-tools/bridge-routing.mjs)

- **定义**：`deployment`、`literal`、`resolveActor`、`resolveBridge`。
- **消费**：插件配置、账号路由、Agent、通道、发送者和会话键。
- **生产**：经过校验的后端 origin、密钥路径和可信身份信息，或抛出路由、配置、身份错误。
- **分支**：限制 HTTP/HTTPS origin 和绝对密钥路径；配置 `accountRoutes` 时按账号选择并检查 Agent、后端及密钥路径的隔离；旧配置仅接受默认账号。身份可从可信发送者或匹配的私聊会话取得；两者冲突时拒绝。Agent 或私聊会话格式不匹配时拒绝。
- **顺序约束与前置假设原文**：
  - 第 1 行：`Shared by model tools and trusted channel uploads. Never select a route from tool arguments.`
  - 第 15–18 行的关键句：`When both are present they must agree; a mismatch is rejected rather than resolved.`
  - 第 59 行：`Compatibility with the deployed single-account plugin; never applies to a named account.`

## 7. `utide-crm-tools/conversation.mjs`

[源码](D:/铭肽-PRO/utide-crm-tools/conversation.mjs)

- **定义**：`WAIT`、`pending`、`identity`、`bounded`、`canonical`、`ConversationStore`。类方法为 `constructor`、`file`、`read`、`write`、`rows`、`bind`、`previewRequestKey`、`ask`、`format`、`syncOptions`、`pageText`、`deliver`、`undelivered`、`due`、`recover`、`finish`、`continuation`、`answer`、`cardAnswer`、`timeout`。
- **消费**：账号、操作者、会话、任务、原始要求、预览条目、问题类型、选项、页面、卡片回调、当前时间与发送函数。
- **生产**：持久化的会话 JSON、预览请求键、问题与分页内容、续办上下文、取消或完成状态。通过传入发送函数投递文字或卡片。
- **分支**：
  - 读取时校验身份；文件不存在返回空。绑定校验必要字段。相同规范化预览复用请求键，修订数量超限拒绝。
  - 审核问题检查原始文字里的负责人指定与结构化负责人是否一致。已有审核未完成时限制覆盖。只读展示可与已答或完成的确认分开存放。
  - 问题分选择、缺项、确认。选项数量、分页、推荐下标不合法时拒绝。涉及收件人、发送或合并草稿的选择改为明确确认。
  - 投递按卡片能力和页面内容选择卡片或文字；成功后重新检查问题仍是同一版本，再标记送达。重启恢复区分未送达、等待及中断状态。
  - 回答处理只读清单、翻页、取消、新任务、带附件消息、独立确认词、编号、无联系人放宽选项和补充文字。卡片验证失败返回已失效提示。超时续办依赖题目、截止时间与推荐选项。
  - **模型参与**：问题及选项可来自工具请求；是否送达、用户实际选项和超时条件由状态机判断。`continuation` 中仍存在给模型的确认指令文本，通道另有直接消费确认的分支。
- **顺序约束与前置假设原文**：
  - 第 1 行：`One gateway owns each bot. Synchronous transitions share its existing per-chat queue.`
  - 第 63–64 行：`A live CRM review owns its question id: replacing it would invalidate the signed review` / `and make every later confirm fail with "not confirmed". Cancel or complete it first.`
  - 第 216–217 行：`Normalize only standalone answers to a delivered CRM review. Compound` / `requests remain edits, never implicit permission for the old payload.`
  - 第 232 行：`Paged review: the user must page through every chunk before approving.`

## 8. `utide-crm-tools/crm-review.mjs`

[源码](D:/铭肽-PRO/utide-crm-tools/crm-review.mjs)

- **定义**：`file`、`sign`、`saveCRMReview`、`readCRMReview`、`crmReviewAllows`。
- **消费**：存储目录、账号与会话身份、密钥、预览目标、问题编号、任务、有效期、范围哈希、页数、允许回答及当前问题状态。
- **生产**：签名审核文件、读取后验证通过的审核对象或 `null`、允许确认的布尔值。保存通过临时文件重命名完成。
- **分支**：读取异常、签名长度不符、签名不符或过期返回空。目标、问题、任务、范围不匹配，自动续办、缺项问题、未读完或未送达必要页面时拒绝。最后检查回答是否允许，并接受已回答状态，或明确标记已确认的完成状态。
- **顺序约束与前置假设原文**：
  - 第 18 行：`The approved range must be the exact range the user was shown.`
  - 第 21 行：`if(review.pageCount && Array.isArray(active.question.pages) && (active.question.deliveredCursor??-1)<review.pageCount-1)return false;`

## 9. `utide-crm-tools/review-card.mjs`

[源码](D:/铭肽-PRO/utide-crm-tools/review-card.mjs)

- **定义**：`actions`、`eventKey`、`reviewCard`、`reviewCardAnswer`、`createReviewSender`，以及其内部 `send`。
- **消费**：问题状态、页码、选项、卡片随机值、回调中的 `task_id` 和 `event_key`，以及企微 WebSocket 客户端、帧和聊天 ID。
- **生产**：企微卡片载荷、映射后的动作或无效结果。发送器可发 Markdown、发卡片或更新卡片。
- **分支**：非首页才加入上一页。回调缺少卡片信息、问题未等待、任务不符或动作键不符时无有效动作。字符串走 Markdown。卡片对应当前回调任务时尝试更新原卡片；缺少 SDK 更新能力则报错。其他卡片走发送路径。
- **顺序约束与前置假设原文**：
  - 第 22 行：`The channel adapter opts into cards; all existing string senders stay compatible.`
  - 第 29 行：`Card update unavailable; no new approval card was sent`

## 10. `utide-crm-tools/review-renderer.mjs`

[源码](D:/铭肽-PRO/utide-crm-tools/review-renderer.mjs)

- **定义**：`clean`、`joined`、`renderReviewText`、`crmReviewDocument`、`reviewCardPages`。分页函数内部定义 `flush`。
- **消费**：结构化展示文档、分组、行、字段、备注，以及 CRM 预览条目、审核状态、匹配候选和后端结果。
- **生产**：规范化文字、CRM 审核展示文档、卡片分页数据。没有外部调用或业务写入。
- **分支**：空组跳过；根据 `ok`、`confirmable`、`fixable`、`duplicate` 分组。缺少已知状态时根据是否有结果选默认组。有原负责人、拟负责人、建议去向、历史提示、商机或活动时附加对应字段。有疑似重复时列候选，截断时追加提示。有正常组时调整展示次序。分页按 UTF-8 字节长度和每页行块数切分，过长单行继续拆页。
- **顺序约束与前置假设原文**：
  - 第 1 行：`Business adapters provide structured content; this renderer owns the layout.`
  - 第 60 行：`Keep each row together when possible. Long rows continue on numbered pages.`

## 本批文件里我没把握的地方

- **分支穷尽性**。`src/index.ts` 的工具工厂和各层 schema 较长，上面列了主要动作和守卫，未逐项展开所有嵌套 schema 字段、匿名回调及短路表达式。其余文件也按可观察行为归并了部分分支。
- **静态清单与实际注册的差异**。源码有主体核实相关定义，JSON 契约清单里未见同名工具。仅凭这两个文件无法确定特定 OpenClaw 版本最后对模型开放了哪些工具。
- **分页说明与实际允许确认的边界**。源码同时出现“逐页看完”的注释、`confirmAfter` 和签名审核的页数检查。具体哪一页可以确认，要以调用方为该类卡片写入的字段为准。
- **附件和卡片的运行时行为**。源码能说明协调和校验条件，不能证明企微客户端的实际到达顺序、卡片更新能力或部署已加载这些本地文件。
- **续办的最终路径**。会话存储还会生成提示模型确认的文本，通道代码也可直接提交单条与批次确认。哪条路径实际命中，取决于入站回调、会话状态、审核证明和运行版本。

## 第二组：API、权限与 CRM 录入

以下为本地 Python 源码的静态精读。条件以源码表达式保留，依赖和副作用按函数归组。

### `app/api.py`

[源码](D:/铭肽-PRO/app/api.py)

- 第 16 行定义 `app`。
- 第 21 行定义 `local_agent`。
- 第 71 行类 `AgentChatInput`。字段：message, confirmation_token, actor_userid, chat_type, mail_action, mail_send_action, mail_cleanup_action, lead_action, mail_batch_action, research_action

**`recover_approved_smtp_queue`（第 24 行）**

- 输入参数：``。
- 装饰器：app.on_event('startup')
- 调用依赖：`app.on_event`, `os.getenv`, `BatchSendingService().recover_queued`, `BatchSendingService`, `logging.getLogger('utide.mail.sending').warning`, `logging.getLogger`。
- 数据读取、配置或写入调用：第 25 行 `os.getenv('UTIDE_MAIL_SEND_ENABLED')`。
- 返回值：第 25 行 `None`。
- 分支：第 25 行 `os.getenv('UTIDE_MAIL_SEND_ENABLED') != '1'` 成立时执行该分支；第 28 行捕获 `Exception`。

**`enforce_identity`（第 33 行）**

- 输入参数：`request: Request, call_next`。
- 装饰器：app.middleware('http')
- 调用依赖：`app.middleware`, `request.url.path.startswith`, `call_next`, `acl.authenticate`, `acl.reject_identity_parameters`, `dict`, `request.stream`, `len`, `HTTPException`, `chunks.append`, `b''.join`, `json.loads`, `request.body`, `str`, `JSONResponse`, `acl.audit`, `getattr`。
- 返回值：第 35 行 `await call_next(request)`；第 57 行 `response`；第 60 行 `JSONResponse({'detail': exc.detail}, status_code=exc.status_code)`；第 63 行 `JSONResponse({'detail': '权限服务暂不可用'}, status_code=503)`。
- 分支：第 34 行 `not request.url.path.startswith('/api/')` 成立时执行该分支；第 40 行 `request.method in ('POST', 'PUT', 'PATCH')` 成立时执行该分支；第 43 行 `request.url.path in ('/api/agent/mail-batches/upload', '/api/agent/exhibitors/upload', '/api/agent/files/upload')` 成立时执行该分支；第 48 行 `size > 12 * 1024 * 1024` 成立时执行该分支；第 52 行捕获 `(ValueError, UnicodeDecodeError)`；第 58 行捕获 `HTTPException`；第 61 行捕获 `Exception`。

**`local_agent_page`（第 85 行）**

- 输入参数：``。
- 装饰器：app.get('/agent', response_class=HTMLResponse)
- 调用依赖：`app.get`。
- 返回值：第 86 行 `'<html lang="zh-CN"><meta charset="utf-8"><p>CRM 操作已启用用户隔离，请在企业微信私聊机器人使用。</p></html>'`。

**`save_grant`（第 89 行）**

- 输入参数：`request`。
- 调用依赖：`mapped_mail_grant`, `verify_save_grant`, `getattr`。
- 返回值：第 93 行 `mapped_mail_grant(request, verify_save_grant(request.headers, getattr(request.state, 'audit_actor', None)))`；第 95 行 `None`。
- 分支：第 94 行捕获 `Exception`。

**`mapped_mail_grant`（第 97 行）**

- 输入参数：`request, claims`。
- 调用依赖：`getattr`, `claims.get`。
- 返回值：第 99 行 `None`；第 101 行 `None`；第 102 行 `{**claims, 'transport_actor': transport, 'actor': request.state.principal.userid}`。
- 分支：第 99 行 `not claims` 成立时执行该分支；第 101 行 `not transport or claims.get('actor') != transport` 成立时执行该分支。

**`local_agent_chat`（第 106 行）**

- 输入参数：`data: AgentChatInput, request: Request`。
- 装饰器：app.post('/api/agent/chat')
- 调用依赖：`app.post`, `save_grant`, `sum`, `data.message.strip`, `getattr`, `mapped_mail_grant`, `verify_save_grant`, `request.headers.get`, `CleanupService().handle`, `CleanupService`, `data.research_action.get`, `handle_company_research`, `handle_research`, `JSONResponse`, `HTTPException`, `str(data.mail_send_action.get('action', '')).startswith`, `str`, `data.mail_send_action.get`, `BatchSendingService().handle`, `BatchSendingService`, `verify_batch_send_grant`, `SendingService().handle`, `SendingService`, `verify_send_grant`, `draft_conflict_result`, `(data.confirmation_token or '').startswith`, `BatchService`, `ValueError`, `service.confirm`, `service.handle`, `LeadService`, `data.confirmation_token.startswith`, `PilotService`, `pilot.confirm`, `grant.get`, `(data.mail_action or {}).get`, `pilot.save_reviewed`, `pilot.preview_only`, `pilot.handle`, `local_agent.repository.audit`, `pilot_users`, `PilotService().handle`, `any`, `mail_setup.authorized`, `mail_setup.saved_account`, `mail_setup.issue`, `os.getenv`, `local_agent.handle`。
- 数据读取、配置或写入调用：第 105 行 `app.post('/api/agent/chat')`；第 232 行 `os.getenv('UTIDE_MAIL_SETUP_MODE')`。
- 返回值：第 112 行 `{'type': 'error', 'message': '邮件批次、线索、单封邮件、自由文本及确认必须分开提交。'}`；第 120 行 `CleanupService().handle(request.state.principal, data.mail_cleanup_action, confirmation, context)`；第 121 行 `{'type': 'error', 'state': 'cleanup_blocked', 'message': '清理目标、版本或格式无法核实；未自动重试，请查看清理状态。'}`；第 127 行 `handle_company_research(request.state.principal, data.research_action)`；第 129 行 `handle_research(request.state.principal, data.research_action)`；第 133 行 `JSONResponse({'type': 'error', 'error_code': 'research_schema_missing', 'message': '公司调查数据库尚未完成迁移，请联系管理员；不要改用浏览器重试。'}, status_code=503)`；第 135 行 `{'type': 'error', 'message': '调查请求无效，请核对公司名称、官网或本人任务。'}`；第 146 行 `BatchSendingService().handle(request.state.principal, data.mail_send_action, mapped_mail_grant(request, verify_batch_send_grant(request.headers, getattr(request.state, 'audit_actor', None))), context)`；第 148 行 `SendingService().handle(request.state.principal, data.mail_send_action, mapped_mail_grant(request, verify_send_grant(request.headers, getattr(request.state, 'audit_actor', None))), mapped_mail_grant(request, verify_save_grant({'x-utide-grant': request.headers.get('x-utide-context-grant')}, getattr(request.state, 'audit_actor', None))))`；第 154 行 `result`；第 156 行 `{'type': 'error', 'state': 'send_blocked', 'message': '本轮发送授权已使用，请查状态；不要重复发送。'}`；第 158 行 `JSONResponse({'type': 'error', 'error_code': 'send_schema_missing', 'message': '发送记录尚未迁移；未发送。'}, status_code=503)`；第 160 行 `{'type': 'error', 'state': 'send_blocked', 'message': '发送参数无效、预览过期或草稿变化，请重新核对；不要重试发送。'}`；第 168 行 `service.confirm(request.state.principal, data.confirmation_token)`；第 169 行 `service.handle(request.state.principal, data.mail_batch_action, grant=grant)`；第 173 行 `{'type': 'error', 'message': '邮件批次请求无效、审核已过期或内容/权限发生变化，请查看批次后重新审核。'}`；第 183 行 `service.confirm(request.state.principal, data.confirmation_token)`；第 184 行 `service.handle(request.state.principal, data.lead_action)`；第 188 行 `{'type': 'error', 'message': '线索请求无效、资料变化或存在冲突，请核对后重新审核。'}`；第 208 行 `result`；第 212 行 `{'type': 'error', 'message': '邮箱请求无效、内容发生冲突或配置未就绪，请核对草稿/邮箱状态与输入。'}`；第 215 行 `PilotService().handle(request.state.principal, {'action': action})`；第 217 行 `{'type': 'forbidden', 'message': '参展商名单及联系人结果请在机器人私聊中查看。'}`；第 221 行 `{'type': 'forbidden', 'message': '邮箱配置只能在机器人私聊中操作，请勿在群聊发送授权码。'}`；第 226 行 `{'type': 'result', 'message': '已保存配置并通过过IMAP验证（非实时连接检测）。' if config else '尚未绑定本人邮箱，请联系管理员。'}`；第 228 行 `{'type': 'result', 'message': f'请打开个人邮箱配置页面：{link}\n链接10分钟有效，仅本人使用，请勿转发。不要在聊天中发送授权码。'}`；第 230 行 `{'type': 'error', 'message': str(exc)}`；第 232 行 `{'type': 'blocked', 'message': '请勿在聊天中提交密码或授权码，请联系管理员在服务器端配置。' if os.getenv('UTIDE_MAIL_SETUP_MODE') == 'admin' else '请勿在聊天中提交密码或授权码，请私聊发送“配置我的邮箱”。'}`；第 234 行 `local_agent.handle(data.message, data.confirmation_token, data.actor_userid)`。
- 分支：第 111 行 `actions > 1 or (actions and (data.confirmation_token or data.message.strip()))` 成立时执行该分支；第 113 行 `data.mail_cleanup_action is not None` 成立时执行该分支；第 121 行捕获 `ValueError`；第 122 行 `data.research_action is not None` 成立时执行该分支；第 125 行 `data.research_action.get('action') in ('company_start', 'company_status', 'company_step')` 成立时执行该分支；第 130 行捕获 `HTTPException`；第 132 行捕获 `UndefinedTable`；第 134 行捕获 `ValueError`；第 136 行 `data.mail_send_action is not None` 成立时执行该分支；第 137 行 `data.confirmation_token` 成立时执行该分支；第 143 行 `str(data.mail_send_action.get('action', '')).startswith('batch_')` 成立时执行该分支；第 151 行捕获 `DraftConflict`；第 155 行捕获 `UniqueViolation`；第 157 行捕获 `UndefinedTable`；第 159 行捕获 `ValueError`；第 162 行 `data.mail_batch_action is not None or (data.confirmation_token or '').startswith('mb.')` 成立时执行该分支；第 166 行 `data.confirmation_token` 成立时执行该分支；第 167 行 `data.message.strip()` 成立时执行该分支；第 170 行捕获 `HTTPException`；第 172 行捕获 `ValueError`；第 174 行 `data.lead_action is not None or (data.confirmation_token or '').startswith('lc.')` 成立时执行该分支；第 177 行 `data.mail_action is not None or data.message.strip()` 成立时执行该分支；第 180 行 `data.confirmation_token` 成立时执行该分支；第 181 行 `data.lead_action is not None or not data.confirmation_token.startswith('lc.')` 成立时执行该分支；第 185 行捕获 `HTTPException`；第 187 行捕获 `ValueError`；第 189 行 `data.mail_action is not None or (data.confirmation_token or '').startswith('mp.')` 成立时执行该分支；第 192 行 `data.confirmation_token` 成立时执行该分支，否则走备选分支；第 193 行 `data.mail_action is not None or data.message.strip()` 成立时执行该分支；第 196 行 `grant and grant.get('intent') == 'save' and ((data.mail_action or {}).get('action') == 'draft')` 成立时执行该分支，否则走备选分支；第 199 行 `grant and grant.get('intent') == 'no_save' and ((data.mail_action or {}).get('action') == 'draft')` 成立时执行该分支，否则走备选分支；第 202 行 `data.message.strip()` 成立时执行该分支；第 204 行 `(data.mail_action or {}).get('action') == 'draft_read'` 成立时执行该分支，否则走备选分支；第 209 行捕获 `HTTPException`；第 211 行捕获 `ValueError`；第 213 行 `data.actor_userid in pilot_users() and data.message.strip() in {'我的邮箱', '邮箱状态', '查看我的邮件', '同步我的邮箱'}` 成立时执行该分支；第 216 行 `data.actor_userid and data.chat_type == 'group' and any((w in data.message for w in ('参展商', '名单')))` 成立时执行该分支；第 218 行 `data.message.strip() in {'配置我的邮箱', '查看我的邮箱连接状态'}` 成立时执行该分支；第 220 行 `data.chat_type != 'single'` 成立时执行该分支；第 224 行 `data.message.strip() == '查看我的邮箱连接状态'` 成立时执行该分支；第 226 行 `config` 成立时执行该分支，否则走备选分支；第 229 行捕获 `ValueError`；第 231 行 `any((word in data.message for word in ('授权码', '密码')))` 成立时执行该分支；第 232 行 `os.getenv('UTIDE_MAIL_SETUP_MODE') == 'admin'` 成立时执行该分支，否则走备选分支；第 239 行捕获 `HTTPException`；第 241 行捕获 `Exception`。

**`document_file_upload`（第 250 行）**

- 输入参数：`request: Request`。
- 装饰器：app.post('/api/agent/files/upload')
- 调用依赖：`app.post`, `request.json`, `ValueError`, `isinstance`, `set`, `data.get`, `FileService().upload`, `base64.b64decode`, `FileService`, `HTTPException`。
- 数据读取、配置或写入调用：第 249 行 `app.post('/api/agent/files/upload')`。
- 返回值：第 257 行 `{'ok': True}`；第 259 行 `FileService().upload(request.state.principal, data['filename'], base64.b64decode(data['content'], validate=True))`。
- 分支：第 256 行 `not isinstance(data, dict) or set(data) - {'filename', 'content', 'preflight'}` 成立时执行该分支；第 257 行 `data.get('preflight') is True` 成立时执行该分支；第 258 行 `not isinstance(data.get('filename'), str) or not isinstance(data.get('content'), str)` 成立时执行该分支；第 260 行捕获 `(ValueError, binascii.Error)`。

**`document_file_action`（第 264 行）**

- 输入参数：`data: dict, request: Request`。
- 装饰器：app.post('/api/agent/files/action')
- 调用依赖：`app.post`, `FileService().handle`, `FileService`, `HTTPException`。
- 数据读取、配置或写入调用：第 263 行 `app.post('/api/agent/files/action')`。
- 返回值：第 266 行 `FileService().handle(request.state.principal, data)`。
- 分支：第 267 行捕获 `ValueError`。

**`mail_batch_upload`（第 271 行）**

- 输入参数：`request: Request`。
- 装饰器：app.post('/api/agent/mail-batches/upload')
- 调用依赖：`app.post`, `request.json`, `isinstance`, `set`, `ValueError`, `BatchService`, `data.get`, `service.authorize`, `len`, `service.upload`, `base64.b64decode`, `HTTPException`, `str`。
- 数据读取、配置或写入调用：第 270 行 `app.post('/api/agent/mail-batches/upload')`。
- 返回值：第 282 行 `{'ok': True}`；第 287 行 `service.upload(request.state.principal, data['filename'], base64.b64decode(data['content'], validate=True), data.get('sheet'))`。
- 分支：第 277 行 `not isinstance(data, dict) or set(data) - {'filename', 'content', 'sheet', 'preflight'}` 成立时执行该分支；第 280 行 `data.get('preflight') is True` 成立时执行该分支；第 283 行 `not isinstance(data.get('filename'), str) or not isinstance(data.get('content'), str)` 成立时执行该分支；第 285 行 `data.get('sheet') is not None and (not isinstance(data['sheet'], str) or len(data['sheet']) > 100)` 成立时执行该分支；第 288 行捕获 `HTTPException`；第 290 行捕获 `(ValueError, binascii.Error)`。

**`exhibitor_upload`（第 294 行）**

- 输入参数：`request: Request`。
- 装饰器：app.post('/api/agent/exhibitors/upload')
- 调用依赖：`app.post`, `request.state.principal.require`, `request.stream`, `len`, `HTTPException`, `json.loads`, `local_agent.repository.get_user`, `data.get`, `exhibitors.upload`, `base64.b64decode`。
- 数据读取、配置或写入调用：第 293 行 `app.post('/api/agent/exhibitors/upload')`。
- 返回值：第 310 行 `{'ok': True}`；第 312 行 `{'message': f"已接收{result['original']}条，精确去重后{result['count']}家。请发送“初筛参展商”或“筛选参展商并深挖联系人”。未调用AI、未录入CRM。"}`。
- 分支：第 302 行 `len(content) > 12 * 1024 * 1024` 成立时执行该分支；第 307 行 `not user or not user['is_active']` 成立时执行该分支；第 309 行 `data.get('preflight')` 成立时执行该分支；第 313 行捕获 `HTTPException`；第 315 行捕获 `Exception`。

**`health_check`（第 323 行）**

- 输入参数：``。
- 装饰器：app.get('/health')
- 调用依赖：`app.get`。
- 返回值：第 324 行 `{'status': 'ok', 'service': 'utide-crm-api'}`。

**`search_customers`（第 333 行）**

- 输入参数：`request: Request, q: str='', limit: int=Query(10, ge=1, le=50), offset: int=Query(0, ge=0), scope: Literal['own', 'accessible']='accessible'`。
- 装饰器：app.get('/api/customers/search')
- 调用依赖：`app.get`, `Query`, `principal.scope`, `HTTPException`, `q.strip`, `get_connection`, `conn.cursor`, `cur.execute`, `cur.fetchall`, `len`, `results.append`。
- 数据读取、配置或写入调用：第 351 行 `cur.execute('\n                    SELECT\n                        id,\n                        db_customer_code,\n                        customer_name,\n                        customer_type,\n                        country_region,\n                        state,\n                        city,\n                        source,`。
- 返回值：第 415 行 `{'results': results, 'count': len(results), 'requested_scope': scope, 'actual_scope': 'own' if owner is not None else 'accessible', 'limit': limit, 'offset': offset, 'has_more': has_more, 'truncated': has_more, 'next_offset': offset + len(results) if has_more else None, 'request_id': request.state.request_id, 'query_status': 'success'}`。
- 分支：第 342 行 `scope == 'own'` 成立时执行该分支；第 343 行 `not principal.salesperson_id` 成立时执行该分支；第 419 行 `owner is not None` 成立时执行该分支，否则走备选分支；第 424 行 `has_more` 成立时执行该分支，否则走备选分支；第 430 行捕获 `HTTPException`；第 432 行捕获 `Exception`。

**`search_contacts`（第 442 行）**

- 输入参数：`request: Request, q: str, customer_name: Optional[str]=None, limit: int=10`。
- 装饰器：app.get('/api/contacts/search')
- 调用依赖：`app.get`, `request.state.principal.scope`, `q.strip`, `max`, `min`, `get_connection`, `conn.cursor`, `params.extend`, `params.append`, `customer_name.strip`, `cur.execute`, `cur.fetchall`, `results.append`, `len`, `HTTPException`。
- 数据读取、配置或写入调用：第 479 行 `cur.execute(f"\n                    SELECT\n                        c.id,\n                        c.db_contact_code,\n                        c.contact_name,\n                        c.position,\n                        c.department,\n                        c.email,\n                        c.phone,\n                        c.`。
- 返回值：第 452 行 `{'results': [], 'count': 0}`；第 568 行 `{'results': results, 'count': len(results)}`。
- 分支：第 451 行 `not q` 成立时执行该分支；第 473 行 `customer_name` 成立时执行该分支；第 573 行捕获 `HTTPException`；第 575 行捕获 `Exception`。

**`preview_crm_batch`（第 585 行）**

- 输入参数：`data: dict, request: Request`。
- 装饰器：app.post('/api/crm/batches/preview')
- 调用依赖：`app.post`, `BatchService().preview`, `BatchPreview.model_validate`, `BatchService`, `HTTPException`, `intake_error_message`。
- 数据读取、配置或写入调用：第 584 行 `app.post('/api/crm/batches/preview')`。
- 返回值：第 588 行 `BatchService().preview(request.state.principal, BatchPreview.model_validate(data))`。
- 分支：第 589 行捕获 `ValueError`。

**`review_crm_identity`（第 595 行）**

- 输入参数：`data: dict, request: Request`。
- 装饰器：app.post('/api/crm/identity/review')
- 调用依赖：`app.post`, `IdentityReviewAction.model_validate`, `IdentityReviewService`, `IdentityReviewError`, `service.inspect`, `str`, `service.propose`, `item.model_dump`, `HTTPException`, `intake_error_message`。
- 数据读取、配置或写入调用：第 594 行 `app.post('/api/crm/identity/review')`。
- 返回值：第 604 行 `service.inspect(request.state.principal, str(action.batch_id), action.row)`；第 607 行 `service.propose(request.state.principal, action.review_token, [item.model_dump() for item in action.decisions])`。
- 分支：第 601 行 `action.action == 'inspect'` 成立时执行该分支；第 602 行 `not action.batch_id or not action.row or action.review_token or action.decisions` 成立时执行该分支；第 605 行 `not action.review_token or action.batch_id or action.row` 成立时执行该分支；第 609 行捕获 `ValueError`。

**`crm_batch_action`（第 614 行）**

- 输入参数：`data: dict, request: Request`。
- 装饰器：app.post('/api/crm/batches/action')
- 调用依赖：`app.post`, `BatchAction.model_validate`, `HTTPException`, `BatchService().handle`, `str`, `BatchService`, `intake_error_message`。
- 数据读取、配置或写入调用：第 613 行 `app.post('/api/crm/batches/action')`。
- 返回值：第 620 行 `BatchService().handle(request.state.principal, action.action, str(action.batch_id), request.state.request_id, expected_scope_hash=action.scope_hash, include_company_only=action.include_company_only)`。
- 分支：第 618 行 `action.action in ('confirm', 'resume') and (not action.scope_hash)` 成立时执行该分支；第 621 行捕获 `ValueError`。

**`preview_crm_intake`（第 627 行）**

- 输入参数：`data: dict, request: Request`。
- 装饰器：app.post('/api/crm/intake/preview')
- 调用依赖：`app.post`, `IntakeService(connect=get_connection).preview`, `IntakePayload.model_validate`, `IntakeService`, `logging.getLogger('uvicorn.error').info`, `logging.getLogger`, `getattr`, `intake_error_code`, `HTTPException`, `intake_error_message`。
- 数据读取、配置或写入调用：第 626 行 `app.post('/api/crm/intake/preview')`。
- 返回值：第 630 行 `IntakeService(connect=get_connection).preview(request.state.principal, IntakePayload.model_validate(data))`。
- 分支：第 631 行捕获 `ValueError`。

**`confirm_crm_intake`（第 641 行）**

- 输入参数：`data: dict, request: Request`。
- 装饰器：app.post('/api/crm/intake/confirm')
- 调用依赖：`app.post`, `isinstance`, `len`, `type`, `set`, `data.get`, `HTTPException`, `IntakeService(connect=get_connection).confirm`, `IntakeService`, `intake_error_message`。
- 数据读取、配置或写入调用：第 640 行 `app.post('/api/crm/intake/confirm')`。
- 返回值：第 646 行 `IntakeService(connect=get_connection).confirm(request.state.principal, data['confirmation_token'], request.state.request_id, include_company_only=data.get('include_company_only', False))`。
- 分支：第 643 行 `not {'confirmation_token'} <= set(data) <= {'confirmation_token', 'include_company_only'} or not isinstance(data['confirmation_token'], str) or len(data['confirmation_token']) > 200 or (type(data.get('include_company_only', False)) is not bool)` 成立时执行该分支；第 647 行捕获 `ValueError`。

**`create_sales_intake`（第 653 行）**

- 输入参数：`data: SalesIntake, request: Request`。
- 装饰器：app.post('/api/sales-intake')
- 调用依赖：`app.post`, `execute_intake`。
- 数据读取、配置或写入调用：第 652 行 `app.post('/api/sales-intake')`。
- 返回值：第 654 行 `execute_intake(data, request.state.principal, request.state.request_id, get_connection)`。

**`search_ai_customers`（第 658 行）**

- 输入参数：`request: Request, q: str='', limit: int=20`。
- 装饰器：app.get('/api/ai-customers/search')
- 调用依赖：`app.get`, `request.state.principal.scope`, `get_connection`, `conn.cursor`, `cur.execute`, `max`, `min`, `dict`, `cur.fetchall`, `len`。
- 数据读取、配置或写入调用：第 663 行 `cur.execute('SELECT screening_id,company_name,ai_lead_tier,contact_name,\n                contact_email,outreach_owner_userid FROM lead_screening_results\n                WHERE company_name ILIKE %s AND (%s::text IS NULL OR outreach_owner_userid=%s)\n                ORDER BY id DESC LIMIT %s', ('%' + q + '%', owner, owner, max(1`。
- 返回值：第 668 行 `{'results': rows, 'count': len(rows)}`。

**`search_intelligence`（第 672 行）**

- 输入参数：`request: Request, product_name: str='', company_name: str='', signal_category: str='', signal_source: str='', jurisdiction: str='', limit: int=10`。
- 装饰器：app.get('/api/intelligence/search')
- 调用依赖：`app.get`, `request.state.principal.require`, `search_market_intelligence`, `max`, `min`。
- 返回值：第 676 行 `search_market_intelligence(product_name=product_name or None, company_name=company_name or None, signal_category=signal_category or None, signal_source=signal_source or None, jurisdiction=jurisdiction or None, limit=max(1, min(limit, 50)))`。

**顺序约束与前置假设原文**

- 第 65 行：`# Store metadata only; never bodies, mail contents, credentials or signatures.`
- 第 219 行：`# Only trusted local bot transport can issue identity-bound invitations.`

### `app/db.py`

[源码](D:/铭肽-PRO/app/db.py)

- 第 7 行定义 `DB_CONFIG`。

**`get_connection`（第 17 行）**

- 输入参数：``。
- 调用依赖：`psycopg.connect`。
- 返回值：第 18 行 `psycopg.connect(**DB_CONFIG)`。

**顺序约束与前置假设原文**

- 未发现带显式顺序词的注释或事务锁语句。

### `app/access_control.py`

[源码](D:/铭肽-PRO/app/access_control.py)

- 第 20 行定义 `KEY_PATH`。
- 第 53 行类 `Principal`。字段：userid, salesperson_id, display_name, permissions

**`bridge_key`（第 23 行）**

- 输入参数：``。
- 调用依赖：`Path`, `os.getenv`, `path.is_absolute`, `ValueError`, `path.read_bytes().strip`, `path.read_bytes`。
- 数据读取、配置或写入调用：第 25 行 `os.getenv('UTIDE_BRIDGE_KEY_PATH')`。
- 返回值：第 31 行 `key`。
- 分支：第 26 行 `not path.is_absolute()` 成立时执行该分支；第 29 行 `not key` 成立时执行该分支。

**`trusted_bridge_peer`（第 34 行）**

- 输入参数：`host`。
- 调用依赖：`os.getenv`, `ipaddress.ip_network`, `ipaddress.ip_address`, `value.strip`, `raw.split`, `all`, `any`, `network.subnet_of`。
- 数据读取、配置或写入调用：第 36 行 `os.getenv('UTIDE_TRUSTED_BRIDGE_NETWORKS')`。
- 返回值：第 46 行 `False`；第 47 行 `any((peer in network for network in networks))`；第 49 行 `False`。
- 分支：第 37 行 `configured is not None` 成立时执行该分支，否则走备选分支；第 44 行 `not all((any((network.version == allowed.version and network.subnet_of(allowed) for allowed in private_ranges)) for network in networks))` 成立时执行该分支；第 48 行捕获 `(ValueError, TypeError)`。

**`Principal.all`（第 59 行）**

- 输入参数：`self, resource, action`。
- 返回值：第 60 行 `(resource, 'admin') in self.permissions or (resource, action + '_all') in self.permissions`。

**`Principal.require`（第 62 行）**

- 输入参数：`self, resource, action, owner=None`。
- 调用依赖：`self.all`, `HTTPException`。
- 返回值：第 64 行 `None`；第 67 行 `None`。
- 分支：第 63 行 `self.all(resource, action)` 成立时执行该分支；第 65 行 `(resource, action + '_own') in self.permissions and owner is not None and (owner == (self.salesperson_id if resource == 'crm' else self.userid))` 成立时执行该分支；第 66 行 `resource == 'crm'` 成立时执行该分支，否则走备选分支。

**`Principal.scope`（第 70 行）**

- 输入参数：`self, resource, action`。
- 调用依赖：`self.all`, `HTTPException`。
- 返回值：第 72 行 `None`；第 75 行 `owner`。
- 分支：第 71 行 `self.all(resource, action)` 成立时执行该分支；第 73 行 `resource == 'crm'` 成立时执行该分支，否则走备选分支；第 74 行 `owner and (resource, action + '_own') in self.permissions` 成立时执行该分支。

**`load_principal`（第 79 行）**

- 输入参数：`userid`。
- 调用依赖：`HTTPException`, `get_connection`, `conn.cursor`, `cur.execute`, `cur.fetchone`, `frozenset`, `cur.fetchall`, `Principal`。
- 数据读取、配置或写入调用：第 84 行 `cur.execute('SELECT wecom_userid, crm_salesperson_userid, display_name FROM agent_users WHERE wecom_userid=%s AND is_active', (userid,))`；第 88 行 `cur.execute('SELECT resource, scope FROM user_resource_permissions WHERE wecom_userid=%s', (userid,))`。
- 返回值：第 90 行 `Principal(userid, user['crm_salesperson_userid'], user['display_name'], grants)`。
- 分支：第 80 行 `not userid` 成立时执行该分支；第 86 行 `not user` 成立时执行该分支。

**`audit`（第 93 行）**

- 输入参数：`userid, resource, action, outcome, request_id, conn=None`。
- 调用依赖：`c.cursor`, `cur.execute`, `insert`, `get_connection`, `c.commit`。
- 数据读取、配置或写入调用：第 96 行 `cur.execute('INSERT INTO resource_access_audit (wecom_userid, resource, action, outcome, request_id) VALUES (%s,%s,%s,%s,%s)', (userid, resource, action, outcome, request_id))`。
- 分支：第 98 行 `conn is not None` 成立时执行该分支，否则走备选分支。

**`authenticate`（第 106 行）**

- 输入参数：`request: Request`。
- 调用依赖：`h.get`, `secrets.token_hex`, `trusted_bridge_peer`, `HTTPException`, `len`, `nonce.isalnum`, `abs`, `time.time`, `int`, `ValueError`, `request.stream`, `parts.append`, `b''.join`, `'\n'.join`, `hashlib.sha256(body).hexdigest`, `hashlib.sha256`, `hmac.new(bridge_key(), canonical.encode(), hashlib.sha256).hexdigest`, `hmac.new`, `bridge_key`, `canonical.encode`, `hmac.compare_digest`, `get_connection`, `conn.cursor`, `cur.execute`, `cur.fetchone`, `conn.commit`, `json.loads`, `os.getenv`, `isinstance`, `all`, `k.strip`, `v.strip`, `aliases.items`, `load_principal`, `aliases.get`。
- 数据读取、配置或写入调用：第 140 行 `cur.execute('DELETE FROM access_request_nonces WHERE expires_at < NOW()')`；第 141 行 `cur.execute("INSERT INTO access_request_nonces(nonce, expires_at) VALUES (%s, NOW()+INTERVAL '2 minutes') ON CONFLICT DO NOTHING RETURNING nonce", (nonce,))`；第 150 行 `os.getenv('UTIDE_BRIDGE_ACTOR_MAP_JSON')`。
- 返回值：第 160 行 `load_principal(aliases.get(actor, actor))`。
- 分支：第 112 行 `not request.client or not trusted_bridge_peer(request.client.host)` 成立时执行该分支；第 114 行 `not actor or len(actor) > 128 or len(nonce) != 32 or (not nonce.isalnum())` 成立时执行该分支；第 117 行 `abs(time.time() - int(timestamp)) > 60` 成立时执行该分支；第 119 行捕获 `ValueError`；第 125 行 `total > 12 * 1024 * 1024` 成立时执行该分支；第 130 行 `request.url.query` 成立时执行该分支，否则走备选分支；第 133 行 `not hmac.compare_digest(expected, h.get('x-utide-signature', ''))` 成立时执行该分支；第 142 行 `cur.fetchone() is None` 成立时执行该分支；第 145 行 `chat != 'single'` 成立时执行该分支；第 151 行 `not isinstance(aliases, dict) or not all((isinstance(k, str) and isinstance(v, str) and (0 < len(k) <= 128) and (0 < len(v) <= 128) and (k == k.strip()) and (v == v.strip()) for k, v in aliases.items()))` 成立时执行该分支；第 158 行捕获 `(ValueError, TypeError)`。

**`reject_identity_parameters`（第 163 行）**

- 输入参数：`value`。
- 调用依赖：`isinstance`, `value.items`, `k.lower`, `HTTPException`, `reject_identity_parameters`。
- 分支：第 168 行 `isinstance(value, dict)` 成立时执行该分支，否则走备选分支；第 170 行 `k.lower() in forbidden` 成立时执行该分支；第 173 行 `isinstance(value, list)` 成立时执行该分支。

**顺序约束与前置假设原文**

- 第 24 行：`# Provisioned at installation, never generated during requests.`
- 第 148 行：`# Never derive this relationship from model arguments or mailbox addresses.`

### `app/crm/operations.py`

[源码](D:/铭肽-PRO/app/crm/operations.py)

- 第 21 行定义 `LOG`。
- 第 24 行类 `DuplicateCustomerError`。字段：
- 第 28 行类 `IntakePayload`。字段：destination, owner_salesperson_id, customer_id, identity_review_token, identity_review_version, customer, contact, activity, opportunity
- 第 218 行类 `IntakeService`。字段：

**`IntakePayload.strict_fields`（第 42 行）**

- 输入参数：`cls, value`。
- 装饰器：model_validator(mode='before'), classmethod
- 调用依赖：`model_validator`, `isinstance`, `value.get`, `set`, `sorted`, `ValueError`, `', '.join`。
- 返回值：第 50 行 `value`。
- 分支：第 43 行 `isinstance(value, dict)` 成立时执行该分支；第 46 行 `isinstance(fields, dict) and set(fields) - set(model.model_fields)` 成立时执行该分支；第 48 行 `key == 'contact' and 'title' in unknown` 成立时执行该分支，否则走备选分支。

**`IntakePayload.valid_operation`（第 53 行）**

- 输入参数：`self`。
- 装饰器：model_validator(mode='after')
- 调用依赖：`model_validator`, `bool`, `ValueError`, `any`, `self.customer.customer_name.strip`, `self.contact.contact_name.strip`, `self.activity.raw_text.strip`。
- 返回值：第 63 行 `self`；第 82 行 `self`。
- 分支：第 54 行 `bool(self.identity_review_token) != bool(self.identity_review_version)` 成立时执行该分支；第 56 行 `self.identity_review_token and (not self.customer)` 成立时执行该分支；第 58 行 `bool(self.customer_id) == bool(self.customer)` 成立时执行该分支；第 60 行 `self.customer_id and self.owner_salesperson_id` 成立时执行该分支；第 61 行 `self.destination != 'customer' or any((self.contact, self.activity, self.opportunity))` 成立时执行该分支；第 64 行 `not any((self.customer, self.contact, self.activity, self.opportunity))` 成立时执行该分支；第 66 行 `self.customer and (not self.customer.customer_name.strip())` 成立时执行该分支；第 68 行 `self.contact and (not self.contact.contact_name.strip())` 成立时执行该分支；第 70 行 `self.activity and (not self.activity.raw_text.strip())` 成立时执行该分支；第 72 行 `self.opportunity and (not self.opportunity.should_create_or_update)` 成立时执行该分支；第 74 行 `(self.destination != 'customer' or self.owner_salesperson_id) and (not self.customer)` 成立时执行该分支；第 76 行 `self.destination != 'customer' and (self.activity or self.opportunity or self.identity_review_token)` 成立时执行该分支；第 78 行 `self.destination == 'candidate' and (self.contact or self.owner_salesperson_id)` 成立时执行该分支；第 80 行 `self.destination == 'lead' and self.contact and (not self.contact.email)` 成立时执行该分支。

**`authorize`（第 85 行）**

- 输入参数：`p`。
- 调用依赖：`HTTPException`, `p.require`。
- 分支：第 86 行 `not p.salesperson_id` 成立时执行该分支。

**`intake_review_state`（第 90 行）**

- 输入参数：`payload, similar=None`。
- 调用依赖：`similar.get`。
- 返回值：第 91 行 `'fixable'`；第 92 行 `'duplicate'`；第 93 行 `'confirmable' if payload.customer and payload.contact is None and (payload.destination != 'candidate') else 'ok'`。
- 分支：第 91 行 `similar and similar.get('state') == 'unavailable'` 成立时执行该分支；第 92 行 `similar and similar.get('items')` 成立时执行该分支；第 93 行 `payload.customer and payload.contact is None and (payload.destination != 'candidate')` 成立时执行该分支，否则走备选分支。

**`snapshot`（第 96 行）**

- 输入参数：`cur, p, payload, diagnostics=None`。
- 调用依赖：`authorize`, `cur.execute`, `cur.fetchone`, `HTTPException`, `p.require`, `ValueError`, `row[1].get`, `cur.fetchall`, `hashlib.sha256(json.dumps(row, sort_keys=True, default=str).encode()).hexdigest`, `hashlib.sha256`, `json.dumps(row, sort_keys=True, default=str).encode`, `json.dumps`, `guard_customer_intake`, `DuplicateCustomerError`。
- 数据读取、配置或写入调用：第 100 行 `cur.execute('SELECT salesperson_userid,row_to_json(c) FROM customers c WHERE id=%s FOR UPDATE', (payload.customer_id,))`；第 113 行 `cur.execute('SELECT salesperson_userid,row_to_json(t) FROM ' + table + ' t WHERE customer_id=%s ORDER BY id FOR UPDATE', (payload.customer_id,))`。
- 返回值：第 117 行 `hashlib.sha256(json.dumps(row, sort_keys=True, default=str).encode()).hexdigest()`；第 121 行 `'new-customer'`。
- 分支：第 99 行 `payload.customer_id` 成立时执行该分支；第 102 行 `not row` 成立时执行该分支；第 104 行 `payload.owner_salesperson_id` 成立时执行该分支；第 105 行 `row[0] == payload.owner_salesperson_id` 成立时执行该分支；第 107 行 `diagnostics is not None` 成立时执行该分支；第 112 行 `selected is None` 成立时执行该分支；第 119 行 `payload.contact` 成立时执行该分支，否则走备选分支；第 120 行 `existing is not None` 成立时执行该分支。

**`assigned_owner`（第 124 行）**

- 输入参数：`cur, p, payload`。
- 调用依赖：`HTTPException`, `cur.execute`, `cur.fetchone`, `ValueError`, `replace`。
- 数据读取、配置或写入调用：第 129 行 `cur.execute('SELECT display_name FROM agent_users WHERE crm_salesperson_userid=%s AND is_active ORDER BY wecom_userid LIMIT 1', (owner,))`。
- 返回值：第 126 行 `p`；第 132 行 `replace(p, salesperson_id=owner, display_name=row[0] or owner)`。
- 分支：第 126 行 `not owner` 成立时执行该分支；第 127 行 `(payload.customer_id or owner != p.salesperson_id) and ('crm', 'admin') not in p.permissions` 成立时执行该分支；第 131 行 `not row` 成立时执行该分支。

**`write_routed`（第 135 行）**

- 输入参数：`cur, conn, p, payload, digest`。
- 调用依赖：`cur.execute`, `cur.fetchone`, `apply_objects`, `dict`, `name_key`, `(contact.email or '').strip().lower`, `(contact.email or '').strip`, `conn.cursor`, `LeadStore()._ensure`, `LeadStore`, `ValueError`。
- 数据读取、配置或写入调用：第 137 行 `cur.execute('SELECT salesperson_userid FROM customers WHERE id=%s FOR UPDATE', (payload.customer_id,))`；第 139 行 `cur.execute("UPDATE customers SET salesperson_userid=%s,salesperson_name=%s,\n            sync_status='pending',updated_at=NOW() WHERE id=%s RETURNING customer_code", (p.salesperson_id, p.display_name, payload.customer_id))`；第 147 行 `cur.execute("INSERT INTO customer_candidates(source,source_external_id,customer_name,country)\n            VALUES('crm_intake',%s,%s,%s) RETURNING id", (digest, company.customer_name, company.country_region))`。
- 返回值：第 141 行 `{'customer': {'id': payload.customer_id, 'created': False, 'previous_owner': previous, 'owner_salesperson_id': p.salesperson_id, 'owner_display_name': p.display_name, 'customer_code': cur.fetchone()[0]}}`；第 144 行 `apply_objects(cur, p, payload)`；第 149 行 `{'candidate': {'id': cur.fetchone()[0], 'created': True}}`；第 160 行 `{'lead': {'id': result['target_id']}}`。
- 分支：第 136 行 `payload.customer_id and payload.owner_salesperson_id` 成立时执行该分支；第 144 行 `payload.destination == 'customer'` 成立时执行该分支；第 146 行 `payload.destination == 'candidate'` 成立时执行该分支；第 154 行 `contact` 成立时执行该分支，否则走备选分支；第 155 行 `contact` 成立时执行该分支，否则走备选分支；第 158 行 `result['stage'] != 'lead_ready'` 成立时执行该分支。

**`apply_objects`（第 163 行）**

- 输入参数：`cur, p, payload`。
- 调用依赖：`authorize`, `SimpleNamespace`, `payload.model_dump`, `setattr`, `getattr`, `ActorInput`, `write_customer`, `dict`, `cur.execute`, `cur.fetchone`, `result.setdefault`, `write_contact`, `len`, `ValueError`, `cur.fetchall`, `write_opportunity`, `write_activity`。
- 数据读取、配置或写入调用：第 174 行 `cur.execute('SELECT customer_code FROM customers WHERE id=%s', (customer_id,))`；第 185 行 `cur.execute("SELECT id FROM opportunities WHERE customer_id=%s AND LOWER(COALESCE(product_name,''))=LOWER(COALESCE(%s,'')) AND status='open' ORDER BY id FOR UPDATE", (customer_id, payload.opportunity.product_name))`。
- 返回值：第 192 行 `result`。
- 分支：第 170 行 `payload.customer` 成立时执行该分支；第 173 行 `customer_id` 成立时执行该分支；第 176 行 `row and row[0]` 成立时执行该分支；第 179 行 `payload.contact` 成立时执行该分支；第 183 行 `payload.opportunity` 成立时执行该分支；第 186 行 `len(cur.fetchall()) > 1` 成立时执行该分支；第 189 行 `payload.activity` 成立时执行该分支。

**`similar_customers`（第 195 行）**

- 输入参数：`cur, name, excluded_customer_ids=(), excluded_lead_ids=()`。
- 调用依赖：`cur.connection.transaction`, `cur.connection.cursor`, `name_key`, `fuzzy_candidates`, `reader.execute`, `reader.fetchall`, `LOG.warning`, `getattr`, `type`, `dict`, `list`, `(public or {}).get`, `bool`, `public.get`, `len`。
- 数据读取、配置或写入调用：第 207 行 `reader.execute('SELECT company_name, similarity(LOWER(company_name),%s) AS similarity_score\n                    FROM lead_screening_results WHERE LOWER(company_name) %% %s\n                    ORDER BY similarity_score DESC,id LIMIT 5', (key, key))`。
- 返回值：第 213 行 `dict(state='unavailable', items=[])`；第 215 行 `dict(state='ok', items=items[:5], screening_hints=screening_hints, truncated=bool(public.get('truncated')) or len(items) > 5)`。
- 分支：第 203 行 `excluded_customer_ids` 成立时执行该分支，否则走备选分支；第 204 行 `excluded_lead_ids` 成立时执行该分支；第 211 行捕获 `Exception`。

**`IntakeService.__init__`（第 219 行）**

- 输入参数：`self, connect=get_connection, principal_loader=load_principal`。

**`IntakeService.preview`（第 223 行）**

- 输入参数：`self, p, payload`。
- 调用依赖：`authorize`, `secrets.token_urlsafe`, `self.connect`, `conn.cursor`, `assigned_owner`, `snapshot`, `identity_exclusions`, `identity_snapshot`, `similar_customers`, `diagnostics.get`, `cur.execute`, `payload.contact.email.strip().lower`, `payload.contact.email.strip`, `cur.fetchone`, `hashlib.sha256(token.encode()).hexdigest`, `Jsonb`, `payload.model_dump`, `datetime.now`, `timedelta`, `hashlib.sha256`, `token.encode`, `preview.update`, `sender[1].date().isoformat`, `sender[1].date`, `dict`, `intake_review_state`。
- 数据读取、配置或写入调用：第 235 行 `cur.execute("SELECT u.display_name,e.sent_at FROM customer_email_interactions e\n                    JOIN agent_users u ON u.wecom_userid=e.actor_userid\n                    JOIN user_resource_permissions r ON r.wecom_userid=e.actor_userid\n                        AND lower(r.resource)='mail:' || lower(e.mailbox)\n              `；第 245 行 `cur.execute('INSERT INTO crm_operation_previews(token_hash,actor_userid,salesperson_userid,payload,snapshot_hash,expires_at) VALUES(%s,%s,%s,%s,%s,%s)', (hashlib.sha256(token.encode()).hexdigest(), p.userid, p.salesperson_id, Jsonb(payload.model_dump(mode='json')), version, datetime.now(timezone.utc) + timedelta(minutes=10)))`。
- 返回值：第 259 行 `dict(type='confirmation', confirmation_token=token, preview=preview, review_state=intake_review_state(payload, similar), message='请核对后确认；尚未写入业务表，确认后仅保存至PG，企微同步单独报告。')`。
- 分支：第 232 行 `payload.customer` 成立时执行该分支，否则走备选分支；第 234 行 `diagnostics.get('history_note') and payload.contact and payload.contact.email` 成立时执行该分支；第 247 行 `payload.customer` 成立时执行该分支；第 250 行 `payload.destination != 'candidate'` 成立时执行该分支；第 251 行 `diagnostics.get('reassignment')` 成立时执行该分支；第 253 行 `payload.customer and payload.destination != 'candidate' or diagnostics.get('reassignment')` 成立时执行该分支；第 255 行 `diagnostics.get('history_note')` 成立时执行该分支；第 256 行 `sender and sender[0]` 成立时执行该分支；第 257 行 `diagnostics.get('identity_notes')` 成立时执行该分支；第 258 行 `similar is not None` 成立时执行该分支。

**`IntakeService.confirm`（第 263 行）**

- 输入参数：`self, p, token, request_id, include_company_only=False, *, batch_customer_ids=()`。
- 调用依赖：`self.principal_loader`, `HTTPException`, `token.startswith`, `authorize`, `hashlib.sha256(token.encode()).hexdigest`, `hashlib.sha256`, `token.encode`, `self.connect`, `conn.cursor`, `cur.execute`, `cur.fetchone`, `datetime.now`, `ValueError`, `IntakePayload.model_validate`, `assigned_owner`, `identity_exclusions`, `identity_snapshot`, `snapshot`, `intake_review_state`, `similar_customers`, `dict`, `write_routed`, `Jsonb`, `audit`。
- 数据读取、配置或写入调用：第 269 行 `cur.execute('SELECT salesperson_userid,payload,snapshot_hash,expires_at,result FROM crm_operation_previews WHERE token_hash=%s AND actor_userid=%s FOR UPDATE', (digest, fresh.userid))`；第 287 行 `cur.execute('UPDATE crm_operation_previews SET result=%s WHERE token_hash=%s', (Jsonb(result), digest))`。
- 返回值：第 273 行 `row[4]`；第 289 行 `result`。
- 分支：第 265 行 `fresh.userid != p.userid or not token.startswith('ci.')` 成立时执行该分支；第 271 行 `not row` 成立时执行该分支；第 272 行 `row[0] != fresh.salesperson_id` 成立时执行该分支；第 273 行 `row[4] is not None` 成立时执行该分支；第 274 行 `row[3] <= datetime.now(timezone.utc)` 成立时执行该分支；第 276 行 `payload.customer and payload.contact is None and (payload.destination != 'candidate') and (not include_company_only)` 成立时执行该分支；第 281 行 `identity_snapshot(snapshot(cur, fresh, payload), diagnostics) != row[2]` 成立时执行该分支；第 282 行 `payload.customer` 成立时执行该分支；第 284 行 `state == 'duplicate'` 成立时执行该分支；第 285 行 `state == 'fixable'` 成立时执行该分支；第 286 行 `payload.destination == 'customer'` 成立时执行该分支，否则走备选分支；第 286 行 `payload.destination == 'customer'` 成立时执行该分支，否则走备选分支；第 288 行 `payload.customer_id and payload.owner_salesperson_id` 成立时执行该分支，否则走备选分支。

**`identity_snapshot`（第 292 行）**

- 输入参数：`version, diagnostics`。
- 调用依赖：`diagnostics.get`, `hashlib.sha256((version + '\n' + diagnostics['identity_scope']).encode()).hexdigest`, `hashlib.sha256`, `(version + '\n' + diagnostics['identity_scope']).encode`。
- 返回值：第 293 行 `version`；第 294 行 `hashlib.sha256((version + '\n' + diagnostics['identity_scope']).encode()).hexdigest()`。
- 分支：第 293 行 `not diagnostics.get('identity_scope')` 成立时执行该分支。

**`identity_exclusions`（第 297 行）**

- 输入参数：`cur, p, payload, batch_customer_ids=(), diagnostics=None`。
- 调用依赖：`list`, `payload.model_dump`, `reviewed_exclusions`, `ValueError`, `customers.extend`, `diagnostics.update`。
- 返回值：第 307 行 `{**({'excluded_customer_ids': customers} if customers else {}), **({'excluded_lead_ids': leads} if leads else {})}`。
- 分支：第 299 行 `payload.identity_review_token` 成立时执行该分支；第 303 行 `payload.identity_review_version != approved['scope_hash']` 成立时执行该分支；第 306 行 `diagnostics is not None` 成立时执行该分支；第 307 行 `customers` 成立时执行该分支，否则走备选分支；第 308 行 `leads` 成立时执行该分支，否则走备选分支。

**顺序约束与前置假设原文**

- 第 100 行（事务/锁前置证据）：`cur.execute('SELECT salesperson_userid,row_to_json(c) FROM customers c WHERE id=%s FOR UPDATE',(payload.customer_id,))`
- 第 110 行：`# Existing subordinate writers must not inherit broader rights through parent alone.`
- 第 113 行（事务/锁前置证据）：`cur.execute('SELECT salesperson_userid,row_to_json(t) FROM '+table+' t WHERE customer_id=%s ORDER BY id FOR UPDATE',(payload.customer_id,))`
- 第 137 行（事务/锁前置证据）：`cur.execute('SELECT salesperson_userid FROM customers WHERE id=%s FOR UPDATE',(payload.customer_id,))`
- 第 185 行（事务/锁前置证据）：`cur.execute("SELECT id FROM opportunities WHERE customer_id=%s AND LOWER(COALESCE(product_name,''))=LOWER(COALESCE(%s,'')) AND status='open' ORDER BY id FOR UPDATE",(customer_id,payload.opportunity.product_name))`
- 第 269 行（事务/锁前置证据）：`cur.execute('SELECT salesperson_userid,payload,snapshot_hash,expires_at,result FROM crm_operation_previews WHERE token_hash=%s AND actor_userid=%s FOR UPDATE',(digest,fresh.userid))`

### `app/crm/customers.py`

[源码](D:/铭肽-PRO/app/crm/customers.py)


**`write_customer`（第 4 行）**

- 输入参数：`cur, data, principal`。
- 调用依赖：`guard_customer_intake`, `cur.execute`, `cur.fetchall`, `principal.require`, `cur.fetchone`。
- 数据读取、配置或写入调用：第 10 行 `cur.execute('SELECT id,salesperson_userid FROM customers WHERE id=%s FOR UPDATE', (resolved_customer,))`；第 21 行 `cur.execute("\n            INSERT INTO customers (\n                customer_name,\n                customer_type,\n                country_region,\n                source,\n                status,\n                salesperson_userid,\n                salesperson_name,\n                sync_status\n            )\n            VAL`；第 51 行 `cur.execute('\n            UPDATE customers\n            SET db_customer_code = %s\n            WHERE id = %s\n            ', (db_customer_code, customer_id))`。
- 返回值：第 64 行 `(customer_id, customer_created)`。
- 分支：第 7 行 `data.contact` 成立时执行该分支，否则走备选分支；第 9 行 `resolved_customer is not None` 成立时执行该分支；第 14 行 `matches` 成立时执行该分支，否则走备选分支；第 16 行 `row` 成立时执行该分支，否则走备选分支。

**顺序约束与前置假设原文**

- 第 10 行（事务/锁前置证据）：`cur.execute('SELECT id,salesperson_userid FROM customers WHERE id=%s FOR UPDATE',(resolved_customer,))`

### `app/crm/contacts.py`

[源码](D:/铭肽-PRO/app/crm/contacts.py)


**`write_contact`（第 4 行）**

- 输入参数：`cur, data, customer_id`。
- 调用依赖：`cur.execute`, `cur.fetchone`。
- 数据读取、配置或写入调用：第 13 行 `cur.execute('\n                SELECT id\n                FROM contacts\n                WHERE LOWER(email) = LOWER(%s) AND customer_id = %s\n                LIMIT 1\n                ', (data.contact.email, customer_id))`；第 26 行 `cur.execute('\n                SELECT id\n                FROM contacts\n                WHERE\n                    customer_id = %s\n                    AND LOWER(contact_name) = LOWER(%s)\n                LIMIT 1\n                ', (customer_id, data.contact.contact_name))`；第 47 行 `cur.execute("\n                INSERT INTO contacts (\n                    customer_id,\n                    contact_name,\n                    position,\n                    department,\n                    email,\n                    phone,\n                    salesperson_userid,\n                    salesperson_name,\n      `；第 82 行 `cur.execute('\n                UPDATE contacts\n                SET db_contact_code = %s\n                WHERE id = %s\n                ', (db_contact_code, contact_id))`。
- 返回值：第 95 行 `(contact_id, contact_created)`。
- 分支：第 8 行 `data.contact` 成立时执行该分支；第 12 行 `data.contact.email` 成立时执行该分支；第 25 行 `not existing_contact` 成立时执行该分支；第 43 行 `existing_contact` 成立时执行该分支，否则走备选分支。

**顺序约束与前置假设原文**

- 未发现带显式顺序词的注释或事务锁语句。

### `app/crm/opportunities.py`

[源码](D:/铭肽-PRO/app/crm/opportunities.py)


**`write_opportunity`（第 4 行）**

- 输入参数：`cur, data, customer_id, contact_id`。
- 调用依赖：`require_customer_links`, `cur.execute`, `cur.fetchone`。
- 数据读取、配置或写入调用：第 15 行 `cur.execute("\n            SELECT id\n            FROM opportunities\n            WHERE\n                customer_id = %s\n                AND LOWER(COALESCE(product_name, ''))\n                    = LOWER(COALESCE(%s, ''))\n                AND status = 'open'\n            LIMIT 1\n            ", (customer_id, data.opportunity.p`；第 39 行 `cur.execute("\n                UPDATE opportunities\n                SET\n                    contact_id = COALESCE(%s, contact_id),\n                    stage = COALESCE(%s, stage),\n                    expected_quantity_g =\n                        COALESCE(%s, expected_quantity_g),\n                    purchase_frequency =\n `；第 97 行 `cur.execute("\n                INSERT INTO opportunities (\n                    customer_id,\n                    contact_id,\n                    product_name,\n                    stage,\n                    expected_quantity_g,\n                    purchase_frequency,\n\n                    customer_supply_chain_role,\n      `；第 161 行 `cur.execute('\n                UPDATE opportunities\n                SET db_opportunity_code = %s\n                WHERE id = %s\n                ', (db_opportunity_code, opportunity_id))`。
- 返回值：第 174 行 `(opportunity_id, opportunity_created)`。
- 分支：第 8 行 `data.opportunity and data.opportunity.should_create_or_update` 成立时执行该分支；第 34 行 `existing_opportunity` 成立时执行该分支，否则走备选分支。

**顺序约束与前置假设原文**

- 未发现带显式顺序词的注释或事务锁语句。

### `app/crm/activities.py`

[源码](D:/铭肽-PRO/app/crm/activities.py)


**`write_activity`（第 4 行）**

- 输入参数：`cur, data, customer_id, contact_id, opportunity_id`。
- 调用依赖：`require_customer_links`, `cur.execute`, `cur.fetchone`。
- 数据读取、配置或写入调用：第 7 行 `cur.execute("\n        INSERT INTO sales_activities (\n            customer_id,\n            contact_id,\n            opportunity_id,\n\n            activity_type,\n            channel,\n            raw_text,\n            ai_summary,\n\n            product_name,\n            subject,\n\n            customer_request,\n           `；第 128 行 `cur.execute('\n        UPDATE sales_activities\n        SET db_activity_code = %s\n        WHERE id = %s\n        ', (db_activity_code, activity_id))`。
- 返回值：第 139 行 `activity_id`。

**顺序约束与前置假设原文**

- 未发现带显式顺序词的注释或事务锁语句。

### `app/crm/batch.py`

[源码](D:/铭肽-PRO/app/crm/batch.py)

- 第 25 行类 `BatchPreview`。字段：request_key, items
- 第 30 行类 `BatchAction`。字段：action, batch_id, scope_hash, include_company_only
- 第 37 行类 `BatchStore`。字段：
- 第 104 行类 `BatchService`。字段：

**`immutable_scope`（第 12 行）**

- 输入参数：`items`。
- 调用依赖：`enumerate`, `selected[index].append`, `hashlib.sha256(json.dumps(selected, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest`, `hashlib.sha256`, `json.dumps(selected, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode`, `json.dumps`。
- 返回值：第 17 行 `hashlib.sha256(json.dumps(selected, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()`。
- 分支：第 15 行 `'review_state' in item` 成立时执行该分支；第 16 行 `'request_hash' in item` 成立时执行该分支。

**`validate_scope`（第 20 行）**

- 输入参数：`row`。
- 调用依赖：`row.get`, `immutable_scope`, `ValueError`。
- 分支：第 21 行 `not row.get('scope_hash') or row['scope_hash'] != immutable_scope(row['items'])` 成立时执行该分支。

**`BatchStore.replay`（第 38 行）**

- 输入参数：`self, p, batch_id, request_hash`。
- 调用依赖：`get_connection`, `conn.cursor`, `cur.execute`, `cur.fetchone`, `HTTPException`, `any`, `item.get`, `ValueError`。
- 数据读取、配置或写入调用：第 40 行 `cur.execute('SELECT items,salesperson_userid FROM crm_intake_batches WHERE id=%s AND actor_userid=%s', (batch_id, p.userid))`。
- 返回值：第 42 行 `False`；第 46 行 `True`。
- 分支：第 42 行 `row is None` 成立时执行该分支；第 43 行 `row['salesperson_userid'] != p.salesperson_id` 成立时执行该分支；第 44 行 `not row['items'] or any((item.get('request_hash') != request_hash for item in row['items']))` 成立时执行该分支。

**`BatchStore.load`（第 48 行）**

- 输入参数：`self, p, batch_id`。
- 调用依赖：`get_connection`, `conn.cursor`, `cur.execute`, `cur.fetchone`, `HTTPException`, `validate_scope`, `dict`。
- 数据读取、配置或写入调用：第 50 行 `cur.execute('SELECT * FROM crm_intake_batches WHERE id=%s AND actor_userid=%s', (batch_id, p.userid))`。
- 返回值：第 55 行 `dict(row)`。
- 分支：第 52 行 `not row` 成立时执行该分支；第 53 行 `row['salesperson_userid'] != p.salesperson_id` 成立时执行该分支。

**`BatchStore.create`（第 57 行）**

- 输入参数：`self, p, batch_id, items`。
- 调用依赖：`get_connection`, `conn.cursor`, `cur.execute`, `Jsonb`, `immutable_scope`, `cur.fetchone`, `HTTPException`。
- 数据读取、配置或写入调用：第 59 行 `cur.execute("INSERT INTO crm_intake_batches(id,actor_userid,salesperson_userid,items,scope_hash,state) VALUES(%s,%s,%s,%s,%s,'review') ON CONFLICT(id) DO NOTHING RETURNING id", (batch_id, p.userid, p.salesperson_id, Jsonb(items), immutable_scope(items)))`。
- 分支：第 60 行 `not cur.fetchone()` 成立时执行该分支。

**`BatchStore.state`（第 62 行）**

- 输入参数：`self, p, batch_id, state`。
- 调用依赖：`get_connection`, `conn.cursor`, `cur.execute`。
- 数据读取、配置或写入调用：第 64 行 `cur.execute("UPDATE crm_intake_batches SET state=%s WHERE id=%s AND actor_userid=%s AND salesperson_userid=%s AND state<>'cancelled'", (state, batch_id, p.userid, p.salesperson_id))`。

**`BatchStore.result`（第 66 行）**

- 输入参数：`self, p, batch_id, index, result`。
- 调用依赖：`get_connection`, `conn.cursor`, `cur.execute`, `Jsonb`, `str`。
- 数据读取、配置或写入调用：第 68 行 `cur.execute('UPDATE crm_intake_batches SET items=jsonb_set(items,%s,%s) WHERE id=%s AND actor_userid=%s AND salesperson_userid=%s', ([str(index), 'result'], Jsonb(result), batch_id, p.userid, p.salesperson_id))`。

**`BatchStore.approve`（第 70 行）**

- 输入参数：`self, p, batch_id, scope_hash, include_company_only`。
- 调用依赖：`get_connection`, `conn.cursor`, `cur.execute`, `cur.fetchone`, `HTTPException`, `validate_scope`, `ValueError`, `item.get`, `bool`, `Jsonb`。
- 数据读取、配置或写入调用：第 72 行 `cur.execute('SELECT * FROM crm_intake_batches WHERE id=%s AND actor_userid=%s FOR UPDATE', (batch_id, p.userid))`；第 81 行 `cur.execute("UPDATE crm_intake_batches SET state='approved',items=%s WHERE id=%s", (Jsonb(row['items']), batch_id))`。
- 分支：第 74 行 `not row or row['salesperson_userid'] != p.salesperson_id` 成立时执行该分支；第 76 行 `row['state'] == 'cancelled'` 成立时执行该分支；第 77 行 `scope_hash and row['scope_hash'] != scope_hash` 成立时执行该分支；第 79 行 `item['token']` 成立时执行该分支，否则走备选分支。

**`BatchStore.run_item`（第 83 行）**

- 输入参数：`self, p, batch_id, index, execute, expected_scope_hash=None`。
- 调用依赖：`get_connection`, `conn.cursor`, `cur.execute`, `cur.fetchone`, `HTTPException`, `validate_scope`, `ValueError`, `item.get`, `execute`, `dict`, `intake_error_code`, `intake_error_message`, `Jsonb`, `str`。
- 数据读取、配置或写入调用：第 87 行 `cur.execute('SELECT * FROM crm_intake_batches WHERE id=%s AND actor_userid=%s FOR UPDATE', (batch_id, p.userid))`；第 101 行 `cur.execute('UPDATE crm_intake_batches SET items=jsonb_set(items,%s,%s) WHERE id=%s', ([str(index), 'result'], Jsonb(result), batch_id))`。
- 返回值：第 92 行 `False`；第 94 行 `False`；第 95 行 `False`；第 96 行 `False`；第 102 行 `True`。
- 分支：第 89 行 `not row or row['salesperson_userid'] != p.salesperson_id` 成立时执行该分支；第 91 行 `expected_scope_hash and row['scope_hash'] != expected_scope_hash` 成立时执行该分支；第 92 行 `row['state'] != 'approved'` 成立时执行该分支；第 94 行 `item['result'] is not None` 成立时执行该分支；第 95 行 `item.get('review_state') in ('fixable', 'duplicate')` 成立时执行该分支；第 96 行 `'review_state' in item and (not item.get('approved'))` 成立时执行该分支；第 98 行捕获 `(ValueError, HTTPException)`。

**`BatchService.__init__`（第 105 行）**

- 输入参数：`self, store=None, intake=None`。
- 调用依赖：`BatchStore`, `IntakeService`。

**`BatchService.preview`（第 109 行）**

- 输入参数：`self, p, data`。
- 调用依赖：`authorize`, `hashlib.sha256(json.dumps(data.items, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest`, `hashlib.sha256`, `json.dumps(data.items, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode`, `json.dumps`, `getattr`, `self.status`, `replay`, `str`, `enumerate`, `IntakePayload.model_validate`, `self.intake.preview`, `preview.get`, `intake_review_state`, `preview['preview'].get`, `items.append`, `dict`, `payload.model_dump`, `isinstance`, `raw.get`, `raw['customer'].get`, `intake_error_message`, `intake_error_code`, `self.store.create`。
- 返回值：第 113 行 `self.status(p, str(data.request_key))`；第 139 行 `self.status(p, str(data.request_key))`。
- 分支：第 113 行 `replay and replay(p, str(data.request_key), request_hash) is True` 成立时执行该分支；第 122 行 `state == 'duplicate'` 成立时执行该分支，否则走备选分支；第 124 行 `blocked` 成立时执行该分支，否则走备选分支；第 125 行 `blocked` 成立时执行该分支，否则走备选分支；第 126 行捕获 `(ValueError, HTTPException)`；第 127 行 `payload is not None` 成立时执行该分支，否则走备选分支；第 129 行 `isinstance(raw.get('customer'), dict)` 成立时执行该分支，否则走备选分支；第 135 行 `isinstance(error, DuplicateCustomerError)` 成立时执行该分支，否则走备选分支。

**`BatchService.status`（第 141 行）**

- 输入参数：`self, p, batch_id`。
- 调用依赖：`authorize`, `self.store.load`, `dict`, `str`, `row.get`, `immutable_scope`, `item.items`, `any`, `item.get`。
- 返回值：第 144 行 `dict(batch_id=str(batch_id), state=row['state'], scope_hash=row.get('scope_hash') or immutable_scope(row['items']), items=[{k: v for k, v in item.items() if k not in ('token', 'request_hash')} for item in row['items']], has_more=any((item['result'] is None and (row['state'] == 'review' or item.get('approved', 'review_state' not in item)) for item in row['items'])), message='确认录入仅写可直接录入行；没有联系人的也录包含已展示的无联系人行。异常与疑似重复不写入。每次最多10行，resume仅续办已批准范围。')`。

**`BatchService.handle`（第 147 行）**

- 输入参数：`self, p, action, batch_id, request_id, expected_scope_hash=None, include_company_only=False`。
- 调用依赖：`authorize`, `self.store.load`, `self.status`, `self.store.state`, `ValueError`, `row.get`, `self.store.approve`, `enumerate`, `item.get`, `sibling.get`, `(saved.get('objects') or {}).get`, `saved.get`, `customer.get`, `ids.append`, `self.intake.confirm`, `self.store.run_item`。
- 返回值：第 150 行 `self.status(p, batch_id)`；第 153 行 `self.status(p, batch_id)`；第 178 行 `self.intake.confirm(p, token, request_id, include_company_only=True, **options)`；第 179 行 `self.intake.confirm(p, token, request_id, **options)`；第 187 行 `self.status(p, batch_id)`。
- 分支：第 150 行 `action == 'status'` 成立时执行该分支；第 151 行 `action == 'cancel'` 成立时执行该分支；第 154 行 `action not in ('confirm', 'resume')` 成立时执行该分支；第 155 行 `row['state'] == 'cancelled'` 成立时执行该分支；第 156 行 `expected_scope_hash and row.get('scope_hash') != expected_scope_hash` 成立时执行该分支；第 157 行 `action == 'confirm'` 成立时执行该分支，否则走备选分支；第 160 行 `row['state'] != 'approved'` 成立时执行该分支；第 163 行 `item['result'] is not None` 成立时执行该分支；第 164 行 `item.get('review_state') in ('fixable', 'duplicate')` 成立时执行该分支；第 165 行 `'review_state' in item and (not item.get('approved'))` 成立时执行该分支；第 174 行 `saved.get('status') == 'pg_saved' and customer.get('created') is True` 成立时执行该分支；第 176 行 `ids` 成立时执行该分支，否则走备选分支；第 177 行 `item.get('review_state') == 'confirmable'` 成立时执行该分支；第 181 行捕获 `Exception`；第 185 行 `completed` 成立时执行该分支；第 186 行 `processed >= 10` 成立时执行该分支。

**顺序约束与前置假设原文**

- 第 72 行（事务/锁前置证据）：`cur.execute('SELECT * FROM crm_intake_batches WHERE id=%s AND actor_userid=%s FOR UPDATE',(batch_id,p.userid))`
- 第 85 行：`# before an already-running item finishes. No later item starts after it.`
- 第 87 行（事务/锁前置证据）：`cur.execute('SELECT * FROM crm_intake_batches WHERE id=%s AND actor_userid=%s FOR UPDATE',(batch_id,p.userid))`
- 第 168 行：`# Read durable results of this actor's validated batch, never model IDs.`
- 第 183 行：`# confirmation result is durable, so resume never blindly replays.`

### `app/crm/models.py`

[源码](D:/铭肽-PRO/app/crm/models.py)

- 第 7 行类 `CustomerInput`。字段：customer_name, status, customer_type, country_region, source
- 第 14 行类 `ActorInput`。字段：wecom_userid, display_name
- 第 18 行类 `ContactInput`。字段：contact_name, position, department, email, phone
- 第 26 行类 `ActivityInput`。字段：activity_type, channel, raw_text, ai_summary, product_name, subject, customer_request, demand_quantity_g, demand_unit, target_unit_price, target_price_currency, is_quoted, quoted_unit_price, quote_currency, estimated_deal_amount, estimated_deal_currency, main_competitor, main_obstacle, next_action, next_followup_date, lost_reason, pause_reason, duration_minutes, is_effective, is_sample_sent, notes, salesperson
- 第 69 行类 `OpportunityInput`。字段：should_create_or_update, product_name, stage, expected_quantity_g, purchase_frequency, customer_supply_chain_role, purchase_source, purchase_specifications, unit, core_quality_kpi, decision_maker, customer_need, core_concern, next_action, expected_close_cycle
- 第 90 行类 `SalesIntake`。字段：actor, customer, contact, activity, opportunity

**顺序约束与前置假设原文**

- 未发现带显式顺序词的注释或事务锁语句。

### 本批文件里我没把握的地方

- 静态代码无法确认运行镜像与本地源码一致，也无法确认线上约束、角色和环境变量的实际值。
- API 调用的下游服务、副作用与模型选取工具的实际轨迹不在本组代码内。分支条件中的模型提供字段只能说明接口如何处理输入。
- 隐式顺序依赖可能由数据库约束、调用者或跨文件事务建立。摘录只引用本组可见的注释与锁语句。

## 第三组 · 邮箱与草稿

### `app/mail/accounts.py`

- 消费：环境变量和已存授权、操作者与 principal。

- 生产：校验账号映射并构造单邮箱环境；授权时返回邮箱地址。

- 定义：

  - L13 `account_configs(environ=None)`

  - L49 `mail_environment(actor, environ=None)`

  - L83 `authorize_mail(actor, action, principal=None)`

- 分支触发条件（源码条件逐项列出，else 为相应条件不成立，异常处理按捕获类型）：

  - L15 条件 `environ is None`

  - L19 条件 `raw`

  - L22 条件 `not isinstance(configured, dict)`

  - L25 条件 `not re.fullmatch('[A-Za-z0-9_-]{1,100}', actor)`

  - L27 条件 `not isinstance(config, dict) or set(config) - {'address', 'password_env', 'sent_folder', 'drafts_folder'}`

  - L29 条件 `not re.fullmatch('[^\\s<>@]+@[^\\s<>@]+\\.[^\\s<>@]+', config.get('address', ''))`

  - L31 条件 `not re.fullmatch('[A-Z][A-Z0-9_]*', config.get('password_env', ''))`

  - L34 条件 `key in config and (not isinstance(config[key], str) or not config[key] or any((c in config[key] for c in '\r\n\x00')))`

  - L38 条件 `len({f.casefold() for f in folders + ['INBOX']}) != 3`

  - L41 捕获 `(ValueError, TypeError)`

  - L44 条件 `len(addresses) != len(set(addresses))`

  - L50 条件 `environ is None`

  - L51 条件 `not actor`

  - L54 条件 `actor not in configs`

  - L59 条件 `environ is None`

  - L61 条件 `saved and saved.get('address') != address`

  - L63 条件 `saved`

  - L64 条件 `not password`

  - L69 条件 `name.startswith('WECOM_MAIL_') and name.endswith('_APP_PASSWORD')`

  - L86 条件 `principal.userid != actor`

  - L89 条件 `not address`

- 顺序约束或前置假设原文：

  - 未见独立注释声明；限制体现在上述条件与校验中。

### `app/mail/pilot.py`

- 消费：MailAction、principal、本人邮箱、草稿台账、已审核授权和 IMAP 快照。

- 生产：读邮件、准备和确认草稿；写操作台账及 IMAP 草稿，编辑成功后删除旧版。

- 定义：

  - L27 `DraftConflict`

  - L28 `__init__(self, code, message, matching_drafts=None)`

  - L34 `MailAction`

  - L52 `pilot_users()`

  - L63 `connect_mailbox(actor)`

  - L75 `signature(actor)`

  - L81 `quote_folder(folder)`

  - L85 `PilotService`

  - L86 `__init__(self, store=None, principal_loader=None, connector=None, signature_loader=None)`

  - L92 `authorize(self, p, action='read')`

  - L97 `handle(self, p, request, grant=None)`

  - L162 `validate_target(self, p, payload)`

  - L206 `propose(self, p, address, data)`

  - L229 `preview_only(self, p, data, grant=None)`

  - L241 `save_reviewed(self, p, data, grant=None)`

  - L257 `existing_draft_result(self, p, address, row)`

  - L277 `attachment_summary(payload)`

  - L281 `related_draft_version(self, p, address, identifier)`

  - L287 `require_current_draft(self, p, address, identifier, operation_id=None)`

  - L293 `live_snapshot(self, p, address, old, allow_uncertain_read=False)`

  - L307 `prepare_action(self, p, address, data, grant=None, live_merge=False, snapshot=None)`

  - L380 `confirm(self, p, token)`

  - L396 `token_value_class(token)`

  - L407 `record_receipt(self, p, address, token, digest)`

  - L419 `execute_reviewed_action(self, p, address, row, guard=None)`

  - L509 `build_message(address, action_id, payload)`

  - L528 `draft_conflict_result(error)`

  - L536 `exact_draft_candidates(box, old)`

  - L576 `read_draft_snapshot(box, folder, old)`

  - L600 `same_draft_content(raw, old)`

  - L629 `locate_unchanged_draft(box, folder, old)`

- 分支触发条件（源码条件逐项列出，else 为相应条件不成立，异常处理按捕获类型）：

  - L54 条件 `not re.fullmatch('[0-9]{1,9}', raw_limit) or int(raw_limit) < 1`

  - L58 条件 `len(set(users)) != len(users) or len(users) > limit or any((u not in account_configs() for u in users))`

  - L69 捕获 `Exception`

  - L71 捕获 `Exception`

  - L78 条件 `pair`

  - L93 条件 `p.userid not in pilot_users()`

  - L99 条件 `data['action'] in {'draft', 'cancel', 'signature'}`

  - L100 条件 `data['action'] == 'outreach_stats'`

  - L103 条件 `data['action'] == 'signature'`

  - L106 条件 `value`

  - L111 条件 `data['action'] == 'draft_read'`

  - L112 条件 `not data.get('edit_id')`

  - L124 条件 `editable`

  - L127 捕获 `DraftConflict`

  - L130 条件 `data['action'] == 'cancel'`

  - L131 条件 `not data.get('edit_id')`

  - L134 条件 `changed`

  - L135 条件 `data['action'] == 'status'`

  - L138 条件 `data['action'] == 'sync'`

  - L140 条件 `data['action'] == 'list'`

  - L143 条件 `data['action'] == 'followup'`

  - L147 条件 `data['action'] == 'read'`

  - L148 条件 `not data.get('message_id')`

  - L152 条件 `row.get('direction') == 'sent'`

  - L155 条件 `replies`

  - L155 条件 `row.get('message_id')`

  - L164 条件 `(kind is None) != (target_id is None)`

  - L167 条件 `recipient and (not RECIPIENT_RE.fullmatch(recipient))`

  - L170 条件 `kind is None`

  - L172 条件 `payload.get('reply_id')`

  - L175 条件 `reply['direction'] != 'received' or not sender or (recipient and recipient != sender)`

  - L177 条件 `len(sender) > 320 or not RECIPIENT_RE.fullmatch(sender)`

  - L185 条件 `target.get('converted')`

  - L187 条件 `target['blocked']`

  - L189 条件 `payload['to'].strip().lower() not in target['addresses']`

  - L191 条件 `target['contacted'] and (not payload.get('reply_id'))`

  - L193 条件 `payload.get('reply_id')`

  - L200 条件 `reply['direction'] != 'received' or not same or reply['sender'].lower() != payload['to'].lower()`

  - L208 条件 `data.get('edit_id')`

  - L211 捕获 `DraftConflict`

  - L212 条件 `old['payload'].get('_html_body') is not None`

  - L214 条件 `current and (current.get('html_body') is not None or current.get('recovered_identity'))`

  - L217 捕获 `DraftConflict`

  - L221 条件 `not created`

  - L222 条件 `saved['state'] == 'draft_created'`

  - L227 条件 `data.get('edit_id')`

  - L232 条件 `data['action'] != 'draft'`

  - L235 捕获 `DraftConflict`

  - L244 条件 `data['action'] != 'draft'`

  - L247 捕获 `DraftConflict`

  - L250 条件 `not created`

  - L251 条件 `saved['state'] == 'draft_created'`

  - L261 捕获 `DraftConflict`

  - L263 条件 `error.code == 'draft_not_found'`

  - L265 捕获 `Exception`

  - L283 条件 `linked and (linked.get('id') != str(identifier) or linked.get('state') == 'ambiguous')`

  - L289 条件 `related and related.get('id') != str(operation_id)`

  - L295 条件 `not allow_uncertain_read`

  - L296 条件 `old['state'] != 'draft_created' and (not (allow_uncertain_read and old['state'] == 'outcome_unknown'))`

  - L303 条件 `box`

  - L305 捕获 `Exception`

  - L309 条件 `data.get('revision') and (not data.get('edit_id'))`

  - L310 条件 `not data['subject'].strip() or not data['body'].strip() or any((c in data['subject'] + data['to'] for c in '\r\n\x00'))`

  - L313 条件 `data.get('edit_id')`

  - L317 条件 `data.get('target_kind') or data.get('reply_id')`

  - L318 条件 `old['state'] != 'draft_created' or any((data.get(k) != old['payload'].get(k) for k in fixed))`

  - L322 条件 `data.get('attachment_ids') is not None`

  - L325 条件 `data.get('edit_id') and old['payload'].get('attachments')`

  - L327 条件 `live_merge and data.get('edit_id')`

  - L330 条件 `(old['payload'].get('target_kind') or old['payload'].get('reply_id')) and snapshot['payload'].get('to', '') != old['payload'].get('to', '')`

  - L332 条件 `data.get('revision')`

  - L334 捕获 `ValueError`

  - L336 条件 `version['uid'] != snapshot['uid'] or version['hash'] != snapshot['raw_hash'] or version.get('uidvalidity') != snapshot.get('uidvalidity')`

  - L341 条件 `conflicts`

  - L348 条件 `snapshot.get('html_body') is not None`

  - L351 捕获 `ValueError`

  - L356 条件 `len(payload['body']) > 30000 or len(payload['subject']) > 300 or any((c in payload['subject'] + payload['to'] for c in '\r\n\x00'))`

  - L360 条件 `any((c in company for c in '\r\n\x00'))`

  - L362 条件 `not payload['to'] and company`

  - L364 条件 `not payload['subject'].startswith(label)`

  - L366 条件 `len(payload['subject']) > 300`

  - L375 条件 `grant and grant.get('actor') == p.userid and (grant.get('intent') == 'save') and all((grant.get(k) is not None for k in ('session', 'task', 'iat')))`

  - L383 条件 `p.userid != original_user`

  - L388 条件 `not row`

  - L397 条件 `not isinstance(token, str)`

  - L399 条件 `re.search('redact|masked|hidden|脱敏|隐藏|\\*{3}|\\[TOKEN\\]|\\.\\.\\.|…', token, re.I)`

  - L401 条件 `len(token) <= 8`

  - L403 条件 `not token.startswith(('mp.', 'mb.', 'lc.'))`

  - L411 捕获 `Exception`

  - L415 条件 `isinstance(token, str)`

  - L416 条件 `isinstance(token, str)`

  - L422 条件 `row['state'] != 'pending'`

  - L423 条件 `row['state'] == 'draft_created'`

  - L425 条件 `row['expires_at'] <= datetime.now(timezone.utc)`

  - L428 条件 `payload.get('edit_id')`

  - L430 捕获 `DraftConflict`

  - L431 条件 `guard`

  - L432 条件 `fingerprint(self.validate_target(p, payload)) != row['target_hash']`

  - L434 条件 `not self.store.claim(p, address, digest)`

  - L442 条件 `payload.get('edit_id')`

  - L446 条件 `snapshot`

  - L448 条件 `snapshot.get('uidvalidity')`

  - L450 条件 `snapshot and old_location.decode() != snapshot['uid']`

  - L454 条件 `fresh.userid != p.userid`

  - L456 条件 `guard`

  - L457 条件 `self.authorize(fresh, 'write') != address or fingerprint(self.validate_target(fresh, dict(payload))) != row['target_hash']`

  - L466 条件 `status != 'OK'`

  - L469 条件 `old_location`

  - L472 条件 `locate_unchanged_draft(box, folder, old) != old_location`

  - L476 条件 `box.uid('STORE', uid, '+FLAGS.SILENT', '(\\Deleted)')[0] != 'OK'`

  - L479 条件 `box.uid('EXPUNGE', uid)[0] != 'OK'`

  - L490 条件 `payload.get('_merged_with_mailbox')`

  - L492 捕获 `Exception`

  - L493 条件 `attempted`

  - L495 条件 `isinstance(error, DraftConflict)`

  - L499 条件 `attempted`

  - L500 条件 `error.matching_drafts is not None`

  - L502 条件 `attempted`

  - L504 条件 `box`

  - L506 捕获 `Exception`

  - L512 条件 `payload['to']`

  - L516 条件 `payload.get('in_reply_to')`

  - L521 条件 `payload.get('_html_body') is not None`

  - L522 条件 `payload.get('attachments')`

  - L531 条件 `error.matching_drafts is not None`

  - L543 条件 `status != 'OK'`

  - L545 条件 `found and found[0]`

  - L546 条件 `len(uids) > 20`

  - L549 条件 `old.get('payload', {}).get('attachments')`

  - L555 条件 `status == 'OK'`

  - L557 条件 `not raw`

  - L560 条件 `not any((str(value).strip() == str(old['id']) for value in headers.get_all('X-Utide-Draft-ID', [])))`

  - L562 条件 `len(raw) > limit`

  - L565 条件 `parsed.defects`

  - L568 条件 `any((str(value).strip() == str(old['id']) for value in identities))`

  - L570 条件 `len(matches) != 1`

  - L571 条件 `matches`

  - L578 条件 `box.select(quote_folder(folder), readonly=True)[0] != 'OK'`

  - L581 捕获 `DraftConflict`

  - L582 条件 `error.code != 'draft_not_found'`

  - L585 条件 `BytesParser(policy=policy.default).parsebytes(raw).is_multipart()`

  - L594 捕获 `(ValueError, TypeError, LookupError, UnicodeError)`

  - L607 条件 `not isinstance(old.get('payload'), dict) or not old.get('mailbox')`

  - L610 条件 `actual.defects or actual.is_multipart() or actual.get_content_type() != 'text/plain'`

  - L611 条件 `actual.get_content_disposition() is not None`

  - L612 条件 `any((len(actual.get_all(name, [])) > 1 for name in ('Content-Type', 'Content-Transfer-Encoding', 'MIME-Version')))`

  - L615 条件 `any((key.lower().startswith('resent-') for key in actual.keys()))`

  - L618 条件 `len(values) > 1 or any((getattr(value, 'defects', ()) for value in values))`

  - L619 条件 `[str(v) for v in values] != [str(v) for v in expected.get_all(name, [])]`

  - L622 条件 `not isinstance(body, bytes)`

  - L625 捕获 `(ValueError, TypeError, KeyError, LookupError, UnicodeError)`

  - L631 条件 `isinstance(c, bytes)`

  - L632 条件 `old['state'] != 'draft_created' or 'UIDPLUS' not in caps`

  - L634 条件 `box.select(quote_folder(folder), readonly=False)[0] != 'OK'`

  - L636 条件 `old.get('_snapshot')`

  - L644 条件 `not raw or (hashlib.sha256(raw.replace(b'\r\n', b'\n')).hexdigest() != expected and (not same_draft_content(raw, old)))`

- 顺序约束或前置假设原文：

  - L353 `# Preserve the externally read baseline, not a model-provided snapshot.`

  - L373 `# Trusted transport metadata, never accepted from model action fields.`

  - L374 `# Keep it outside the business dedupe fingerprint.`

  - L389 `# Root-cause probe: distinguish a redacted/placeholder value from a real mismatch.`

  - L390 `# Never logs the token itself, never deletes the pending row and never retries.`

  - L452 `# Recheck identity and ownership after connecting, before the external side effect.`

  - L471 `# Recheck after APPEND: a client may have edited/moved the old draft meanwhile.`

  - L552 `# HEADER searches may return unrelated drafts. Bound the transport read`

  - L553 `# globally, then apply the target-specific size limit only after identity.`

  - L589 `# Use the same identity/thread/MIME checks as the HTML path. A mailbox`

  - L590 `# may normalize final newlines or address display names without changing`

  - L591 `# the draft. The raw hash still freezes the exact reviewed version.`

  - L620 `# Decode strictly: replacement characters must never conceal a real edit.`

  - L639 `# Client autosave may leave old revisions marked Deleted until expunge.`

  - L640 `# Those revisions are not editable live drafts and must not make a match ambiguous.`

  - L643 `# Keep the original hash fast path; compare saved content for MIME/header rewrites.`

### `app/mail/attachments.py`

- 消费：操作者、原文件编号、文件元数据、冻结附件及 MIME。

- 生产：校验所有者与路径，冻结文件字节，组装或检查邮件附件。

- 定义：

  - L11 `safe_path(root, *parts)`

  - L20 `AttachmentStore`

  - L21 `__init__(self, root=None, files=None)`

  - L24 `freeze(self, actor, file_ids)`

  - L49 `load(self, item)`

  - L59 `public_attachments(items)`

  - L62 `add_attachments(message, items)`

  - L68 `unwrap_attachments(message, expected)`

- 分支触发条件（源码条件逐项列出，else 为相应条件不成立，异常处理按捕获类型）：

  - L13 条件 `root.is_symlink()`

  - L16 条件 `path.is_symlink()`

  - L17 条件 `not path.resolve().is_relative_to(root.resolve())`

  - L22 条件 `root is not None`

  - L26 条件 `len(ids) > 5 or len(ids) != len(set(ids))`

  - L31 条件 `kind not in TYPES`

  - L35 条件 `total > MAX_TOTAL`

  - L37 条件 `not data or checksum != meta['sha256']`

  - L39 条件 `not filename or len(filename) > 200 or any((c in filename for c in '\r\n\x00/\\'))`

  - L41 条件 `not dest.exists()`

  - L50 条件 `not re.fullmatch('[0-9a-f]{32}', item.get('owner_tag', '')) or not re.fullmatch('[0-9a-f]{64}', item.get('sha256', ''))`

  - L51 条件 `not isinstance(item.get('size'), int) or not 0 < item['size'] <= MAX_TOTAL`

  - L54 条件 `len(data) != item['size'] or hashlib.sha256(data).hexdigest() != item['sha256']`

  - L63 条件 `len(items) > 5 or sum((item['size'] for item in items)) > MAX_TOTAL`

  - L70 条件 `not expected`

  - L71 条件 `len(expected) > 5 or message.get_content_type() != 'multipart/mixed'`

  - L73 条件 `len(parts) != len(expected) + 1`

  - L76 条件 `part.is_multipart() or part.defects or part.get_content_disposition() != 'attachment' or (part.get_filename() != item['filename']) or (part.get_content_type() != item['content_type'])`

  - L77 条件 `not isinstance(raw, bytes) or len(raw) != item['size'] or hashlib.sha256(raw).hexdigest() != item['sha256']`

  - L78 条件 `any((len(part.get_all(name, [])) > 1 for name in ('Content-Type', 'Content-Disposition', 'Content-Transfer-Encoding')))`

- 顺序约束或前置假设原文：

  - 未见独立注释声明；限制体现在上述条件与校验中。

### `app/mail/draft_merge.py`

- 消费：基线、邮箱当前值和拟修改值，草稿、操作者及授权上下文。

- 生产：三方合并结果和冲突字段，签发或校验版本凭证。

- 定义：

  - L11 `MergeConflict`

  - L15 `merge_text(base, current, proposed)`

  - L21 `edits(text)`

  - L39 `merge_fields(base, current, proposed)`

  - L52 `_b64(raw)`

  - L55 `issue_revision(actor, draft, uid, digest, grant=None, conflict=False, now=None, uidvalidity=None)`

  - L65 `verify_revision(token, actor, draft, grant=None, now=None)`

- 分支触发条件（源码条件逐项列出，else 为相应条件不成立，异常处理按捕获类型）：

  - L16 条件 `proposed == base or proposed == current`

  - L17 条件 `current == base`

  - L19 条件 `max(len(original), len(current.splitlines()), len(proposed.splitlines())) > 1000`

  - L27 条件 `edit in existing`

  - L30 条件 `max(a, c) < min(b, d) or (a == b and c == d and (a == c)) or (a == b and c < a < d) or (c == d and a < c < b)`

  - L35 条件 `proposed.endswith('\n') == base.endswith('\n')`

  - L36 条件 `final_newline`

  - L44 条件 `key == 'body'`

  - L45 条件 `wanted == original or wanted == live`

  - L46 条件 `live == original`

  - L48 捕获 `MergeConflict`

  - L56 条件 `now is None`

  - L58 条件 `conflict`

  - L59 条件 `uidvalidity is not None`

  - L66 条件 `now is None`

  - L68 条件 `not isinstance(token, str) or len(token) > 4096`

  - L71 条件 `version != 'dr1' or not hmac.compare_digest(signature, wanted)`

  - L73 条件 `claims['actor'] != actor or claims['draft'] != str(draft) or (not now < claims['exp'] <= now + 600)`

  - L74 条件 `claims['session'] and claims['session'] != grant.get('session')`

  - L75 条件 `claims.get('blocked_jti') and claims['blocked_jti'] == grant.get('jti')`

  - L77 捕获 `(ValueError, TypeError, KeyError, UnicodeError)`

- 顺序约束或前置假设原文：

  - 未见独立注释声明；限制体现在上述条件与校验中。

### `app/mail/draft_recovery.py`

- 消费：IMAP 候选、原草稿及预期 MIME、原标识和线程。

- 生产：返回唯一可证实的快照、版本、UID；不确定时抛草稿冲突。

- 定义：

  - L10 `_addresses(message, name)`

  - L25 `_headers_match(message, expected, allow_to_change=False)`

  - L45 `_decode(part)`

  - L52 `parse_live(raw, old, recovered=False)`

  - L91 `uidvalidity(box)`

  - L99 `_fetch(box, uid, headers=False, limit=200000)`

  - L110 `snapshot(box, uid, raw, old, recovered=False)`

  - L121 `recover_snapshot(box, old)`

  - L149 `frozen_uid(box, proof)`

- 分支触发条件（源码条件逐项列出，else 为相应条件不成立，异常处理按捕获类型）：

  - L12 条件 `len(values) > 1`

  - L15 条件 `defects`

  - L19 条件 `len(result) != 1 or not RECIPIENT_RE.fullmatch(result[0]) or any((type(d).__name__ != 'InvalidHeaderDefect' or str(d) not in allowed for d in defects))`

  - L28 条件 `len(message.get_all(name, [])) > 1`

  - L29 条件 `any((name.lower().startswith('resent-') for name in message.keys()))`

  - L31 条件 `any((getattr(value, 'defects', ()) for value in message.get_all(name, [])))`

  - L33 条件 `message.get_all('Sender', []) or message.get_all('Reply-To', [])`

  - L34 条件 `_addresses(message, 'From') != _addresses(expected, 'From')`

  - L36 条件 `_addresses(message, name)`

  - L38 条件 `len(to) > 1 or (not allow_to_change and to != _addresses(expected, 'To'))`

  - L40 条件 `[str(v) for v in message.get_all(name, [])] != [str(v) for v in expected.get_all(name, [])]`

  - L42 条件 `to`

  - L47 条件 `not isinstance(data, bytes)`

  - L49 条件 `text.endswith('\n')`

  - L56 条件 `not raw or len(raw) > (MAX_RAW if old['payload'].get('attachments') else 200000)`

  - L56 条件 `old['payload'].get('attachments')`

  - L62 条件 `recovered`

  - L63 条件 `identity or str(message.get('Subject', '')) != str(expected['Subject'])`

  - L64 条件 `[str(v).strip() for v in identity] != [str(old['id'])]`

  - L65 条件 `len(message.get_all('Message-ID', [])) != 1 or not str(message['Message-ID']).strip()`

  - L68 条件 `any((p.defects or p.get_filename() or p.get_content_disposition() is not None for p in parts))`

  - L71 条件 `any((len(part.get_all(name, [])) > 1 for name in ('Content-Type', 'Content-Transfer-Encoding', 'MIME-Version')))`

  - L74 条件 `body_message.get_content_type() == 'text/plain' and (not body_message.is_multipart())`

  - L75 条件 `body_message.get_content_type() == 'multipart/alternative' and body_message.is_multipart()`

  - L77 条件 `len(children) != 2 or [p.get_content_type() for p in children] != ['text/plain', 'text/html'] or any((p.is_multipart() for p in children))`

  - L82 条件 `len(body) > 30000 or len(subject) > 300 or (not subject.strip())`

  - L83 条件 `html is not None`

  - L93 条件 `kind and values`

  - L94 条件 `not isinstance(value, bytes) or not value.isdigit() or int(value) < 1`

  - L101 条件 `not 0 < limit <= MAX_RAW`

  - L102 条件 `headers`

  - L104 条件 `status == 'OK'`

  - L105 条件 `not raw or len(raw) > (64000 if headers else limit)`

  - L105 条件 `headers`

  - L112 捕获 `(ValueError, TypeError, LookupError, UnicodeError)`

  - L116 条件 `old['payload'].get('attachments')`

  - L122 条件 `old['payload'].get('attachments')`

  - L126 条件 `status != 'OK'`

  - L127 条件 `found and found[0]`

  - L128 条件 `len(uids) > 50`

  - L132 条件 `header.get_all('X-Utide-Draft-ID', []) or str(header.get('Subject', '')) != str(expected['Subject'])`

  - L134 捕获 `ValueError`

  - L137 捕获 `(ValueError, TypeError, LookupError, UnicodeError)`

  - L140 条件 `unverified`

  - L142 条件 `len(matches) != 1`

  - L143 条件 `matches`

  - L150 条件 `uidvalidity(box) != proof['uidvalidity']`

  - L153 条件 `status == 'OK' and found and found[0]`

  - L155 条件 `uids != [uid]`

  - L157 条件 `hashlib.sha256(raw.replace(b'\r\n', b'\n')).hexdigest() != proof['raw_hash']`

- 顺序约束或前置假设原文：

  - L16 `# Some clients quote RFC2047 display names. These two presentation-only`

  - L17 `# defects do not change the mailbox; routing comparisons still apply.`

  - L84 `# Client-save recovery is decided by unique subject+exact envelope+thread`

  - L85 `# among all bounded candidates, not by unchanged body text. The user may`

  - L86 `# have intentionally edited any paragraph. snapshot() freezes UID/version.`

### `app/mail/sending.py`

- 消费：本人草稿、真实邮箱快照、单封发送授权、SMTP 凭据及状态台账。

- 生产：发送预览、台账状态或 SMTP 提交结果；SMTP 接受与结果不明分开。

- 定义：

  - L23 `submit_smtp(actor, raw, recipient, *, smtp_factory=None)`

  - L56 `SendAction`

  - L63 `SendStore`

  - L64 `create(self, actor, address, draft_id, snapshot, expires_at=None)`

  - L71 `get(self, actor, address, identifier)`

  - L77 `submission_states(self, actor, address, ids)`

  - L81 `summaries(self, actor, address, ids)`

  - L94 `claim(self, actor, address, identifier, grant_key, batch_scope=None)`

  - L127 `finish(self, actor, address, identifier, result)`

  - L135 `SendingService`

  - L136 `__init__(self, store=None, pilot=None, principal_loader=None, sender=None)`

  - L139 `snapshot(self, p, address, draft_id)`

  - L149 `handle(self, principal, request, grant=None, context=None)`

  - L185 `execute_prepared(self, p, address, row, grant_key, batch_scope=None)`

  - L206 `result(row)`

- 分支触发条件（源码条件逐项列出，else 为相应条件不成立，异常处理按捕获类型）：

  - L30 条件 `addresses('From') != [env['WECOM_MAIL_USERNAME'].lower()] or addresses('To') != [recipient.lower()]`

  - L32 条件 `any((headers.get_all(name, []) for name in ('Cc', 'Bcc', 'Sender')))`

  - L37 条件 `code != 250`

  - L39 条件 `code not in (250, 251)`

  - L42 条件 `code == 250`

  - L43 捕获 `smtplib.SMTPDataError`

  - L45 捕获 `Exception`

  - L46 条件 `data_started`

  - L47 条件 `data_started`

  - L49 条件 `box`

  - L51 捕获 `Exception`

  - L53 捕获 `Exception`

  - L75 条件 `not row`

  - L92 条件 `set(rows) != set((str(value) for value in ids))`

  - L97 条件 `batch_scope`

  - L102 条件 `not cur.fetchone()`

  - L105 条件 `not row`

  - L111 条件 `not draft or draft['state'] != 'draft_created'`

  - L113 捕获 `(ValueError, TypeError)`

  - L114 条件 `observation.get('mailbox_state') in ('cleanup_in_progress', 'cleanup_result_unknown')`

  - L115 条件 `observation.get('mailbox_state') == 'in_trash'`

  - L117 条件 `row['created_at'] <= datetime.fromisoformat(observation['checked_at'])`

  - L118 捕获 `(ValueError, KeyError, TypeError)`

  - L122 条件 `cur.fetchone()`

  - L132 条件 `changed.rowcount != 1`

  - L143 条件 `not RECIPIENT_RE.fullmatch(payload['to'])`

  - L146 条件 `issues`

  - L147 条件 `snapshot.get('html_body') is not None`

  - L151 条件 `os.getenv('UTIDE_MAIL_SEND_ENABLED') != '1'`

  - L153 条件 `not p or p.userid != principal.userid`

  - L154 条件 `action.action == 'send'`

  - L155 条件 `action.action == 'preview'`

  - L156 条件 `not action.draft_id or action.send_id`

  - L160 条件 `snapshot['payload'].get('attachments')`

  - L162 条件 `context and context.get('actor') == p.userid`

  - L166 条件 `not action.send_id or action.draft_id`

  - L168 条件 `action.action == 'status'`

  - L169 条件 `not grant or grant.get('intent') != 'send' or grant.get('actor') != p.userid`

  - L171 条件 `'scope' in grant`

  - L174 条件 `grant['scope'] != expected`

  - L180 条件 `not all(expected.values()) or origin != expected`

  - L187 条件 `row['actor_userid'] != p.userid or row['mailbox'] != address`

  - L189 条件 `row['state'] != 'preview'`

  - L190 条件 `row['expires_at'] <= datetime.now(timezone.utc)`

  - L192 条件 `current != row['snapshot']`

  - L194 条件 `batch_scope`

  - L195 条件 `not claimed`

  - L198 捕获 `Exception`

  - L200 捕获 `Exception`

- 顺序约束或前置假设原文：

  - L82 `# One bounded read; never load or return HTML for progress polling.`

  - L95 `# All previews of one draft serialize before checking the irreversible ledger.`

  - L176 `# An unscoped write-and-send instruction may only use a draft saved`

  - L177 `# in this exact trusted inbound turn, never a historical draft.`

  - L186 `# Internal shared executor: callers must hold durable single/batch authorization.`

### `app/mail/sending_batch.py`

- 消费：来源批次或草稿 ID、账号权限、批准范围、冻结草稿和质量规则。

- 生产：预览、状态或队列，后台串行调用发送器并持久化进度和暂停原因。

- 定义：

  - L22 `fingerprint(value)`

  - L23 `BatchSendAction`

  - L32 `BatchSendingService`

  - L33 `__init__(self, store=None, sending=None, source=None, executor=None, sleeper=None)`

  - L36 `fresh(self, actor, address=None)`

  - L42 `source_targets(self, actor, address, source)`

  - L55 `collect(self, p, address, targets)`

  - L82 `preview(self, p, address, action, context)`

  - L100 `handle(self, principal, request, grant=None, context=None)`

  - L129 `status(self, actor, address, row, offset, limit, context)`

  - L153 `check_source(self, actor, address, row)`

  - L160 `run(self, actor, address, job)`

  - L195 `recover_queued(self)`

- 分支触发条件（源码条件逐项列出，else 为相应条件不成立，异常处理按捕获类型）：

  - L38 条件 `not p or p.userid != actor`

  - L40 条件 `address and actual != address`

  - L44 条件 `batch['state'] in ('generating', 'saving')`

  - L46 条件 `len(rows) > 100`

  - L51 条件 `not leaf or leaf['state'] != 'draft_created' or (not leaf.get('id'))`

  - L57 条件 `not ids or len(ids) != len(set(ids))`

  - L60 条件 `set(owned) != set(ids)`

  - L66 条件 `old['state'] != 'draft_created'`

  - L69 条件 `live.get('html_body') is not None`

  - L71 条件 `target['draft_id'] in submitted`

  - L74 条件 `message_key in seen`

  - L78 条件 `box`

  - L80 捕获 `Exception`

  - L83 条件 `bool(action.batch_id) == bool(action.draft_ids)`

  - L84 条件 `action.send_batch_id`

  - L85 条件 `action.batch_id`

  - L90 条件 `existing`

  - L97 条件 `action.batch_id`

  - L98 条件 `any((item['issues'] for item in items))`

  - L102 条件 `os.getenv('UTIDE_MAIL_SEND_ENABLED') != '1'`

  - L104 条件 `action.action == 'batch_preview'`

  - L105 条件 `not action.send_batch_id or action.batch_id or action.draft_ids`

  - L107 条件 `action.action == 'batch_cancel'`

  - L110 条件 `action.action == 'batch_status'`

  - L114 条件 `not grant or grant.get('intent') != 'batch_send' or grant.get('actor') != p.userid or (scope != {'send_batch_id': str(row['id']), 'approval_hash': row['approval_hash']})`

  - L116 条件 `row['policy_version'] != POLICY or any((item['issues'] for item in row['items']))`

  - L117 条件 `row['state'] == 'review'`

  - L120 条件 `any((issues or fingerprint(snapshot) != item['snapshot_hash'] for item, snapshot, issues in current))`

  - L122 条件 `grant.get('exp', float('inf')) <= int(time.time() * 1000)`

  - L125 条件 `row['state'] == 'review' and approved['state'] == 'queued'`

  - L126 条件 `approved['state'] != 'queued'`

  - L135 条件 `payload.get('attachments')`

  - L139 条件 `offset + len(public) < len(records)`

  - L146 条件 `row['state'] != 'review' or offset`

  - L147 条件 `row['state'] == 'review' and offset == 0`

  - L149 条件 `context and context.get('actor') == actor`

  - L154 条件 `not row.get('source_batch_id')`

  - L158 条件 `not actual or any((actual.get(key) != frozen.get(key) for key in ('source_id', 'source_version', 'source_action', 'expected_to')))`

  - L164 条件 `row['state'] != 'queued'`

  - L172 条件 `expected != fresh['approval_hash']`

  - L173 条件 `fresh['state'] == 'cancelled'`

  - L174 条件 `os.getenv('UTIDE_MAIL_SEND_ENABLED') != '1' or fresh['policy_version'] != POLICY or (not fresh.get('deadline')) or (fresh['deadline'] <= datetime.now(timezone.utc))`

  - L181 条件 `record['state'] == 'accepted'`

  - L182 条件 `record['state'] != 'preview' or fingerprint(record['snapshot']) != item['snapshot_hash'] or quality_issues(record['snapshot']['payload'], item.get('expected_to'))`

  - L185 条件 `result['state'] != 'accepted'`

  - L188 条件 `index < len(row['items']) - 1`

  - L190 捕获 `Exception`

  - L191 捕获 `Exception`

  - L196 条件 `os.getenv('UTIDE_MAIL_SEND_ENABLED') != '1'`

- 顺序约束或前置假设原文：

  - L192 `# Never alter another active worker's state or repeat its SMTP operation.`

### `app/mail/send_batch_store.py`

- 消费：账号、邮箱、批次号、版本摘要、授权及状态。

- 生产：读写 PG 批次台账，管理锁、批准、取消和恢复。

- 定义：

  - L10 `SendBatchStore`

  - L11 `get(self, actor, address, job)`

  - L17 `find(self, actor, address, key)`

  - L21 `create(self, actor, address, key, digest, policy, source, items, state)`

  - L35 `approve(self, actor, address, job, digest, grant_key)`

  - L53 `lock(self, actor, address, job)`

  - L61 `state(self, actor, address, job, state, reason='')`

  - L66 `cancel(self, actor, address, job)`

  - L69 `recover_status(self, actor, address, job)`

  - L74 `drafts(self, actor, address, ids)`

  - L79 `pending_approved(self, policy)`

- 分支触发条件（源码条件逐项列出，else 为相应条件不成立，异常处理按捕获类型）：

  - L15 条件 `not row`

  - L20 条件 `row`

  - L26 条件 `existing`

  - L33 条件 `row`

  - L39 条件 `not row`

  - L40 条件 `row['approval_hash'] != digest`

  - L41 条件 `row['state'] != 'review'`

  - L42 条件 `row['expires_at'] <= datetime.now(timezone.utc)`

  - L47 条件 `len(cur.fetchall()) != len(ids)`

  - L58 条件 `not acquired`

  - L72 条件 `conn.execute('SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0))', (key,)).fetchone()[0]`

- 顺序约束或前置假设原文：

  - 未见独立注释声明；限制体现在上述条件与校验中。

### `app/mail/sync.py`

- 消费：授权邮箱、IMAP 目录、UID 检查点和消息 MIME。

- 生产：读邮箱、过滤/解析、落 PG 邮件证据和检查点；另有线程和线索辅助函数。

- 定义：

  - L23 `UIDValidityChanged`

  - L27 `PlainHTML`

  - L28 `__init__(self)`

  - L32 `handle_starttag(self, tag, attrs)`

  - L36 `handle_endtag(self, tag)`

  - L39 `handle_data(self, data)`

  - L43 `clean_mid(value)`

  - L48 `parse_message(raw, fallback)`

  - L81 `uidvalidity(box)`

  - L88 `fetch_batch(box, folder, checkpoint, limit=100)`

  - L131 `persist_batch(conn, p, mailbox, checkpoint, rows, validity, last, complete, reset, store)`

  - L158 `reconcile_threads(conn, p, mailbox, store)`

  - L184 `refresh_lead_states(conn, p, mailbox)`

  - L217 `sync_user(actor, connector=connect_mailbox, principal_loader=load_principal, store=None)`

- 分支触发条件（源码条件逐项列出，else 为相应条件不成立，异常处理按捕获类型）：

  - L33 条件 `tag in ('script', 'style')`

  - L34 条件 `tag in ('p', 'div', 'br')`

  - L37 条件 `tag in ('script', 'style')`

  - L40 条件 `not self.hidden`

  - L45 条件 `value and len(value) <= 998 and (not re.search('[\\s<>]', value))`

  - L56 条件 `when.tzinfo is None`

  - L57 捕获 `(TypeError, ValueError, OverflowError)`

  - L61 条件 `part`

  - L62 捕获 `(LookupError, UnicodeError)`

  - L63 条件 `part`

  - L64 条件 `part and part.get_content_type() == 'text/html'`

  - L69 条件 `len(body) > 40000`

  - L77 条件 `classification == 'security_notice'`

  - L83 条件 `not values or not str(values[0].decode() if isinstance(values[0], bytes) else values[0]).isdigit()`

  - L83 条件 `isinstance(values[0], bytes)`

  - L90 条件 `box.select(quote_folder(folder), readonly=True)[0] != 'OK'`

  - L94 条件 `not checkpoint.get('backfill', True) and reset`

  - L96 条件 `not checkpoint.get('backfill', True) and checkpoint['uidvalidity'] is None`

  - L98 条件 `values`

  - L99 条件 `isinstance(raw, bytes)`

  - L100 条件 `not raw.isdigit() or int(raw) < 1`

  - L103 条件 `reset`

  - L105 条件 `checkpoint['since_date']`

  - L108 条件 `status != 'OK'`

  - L109 条件 `found and found[0]`

  - L113 条件 `status != 'OK' or not meta or meta[0] is None`

  - L115 条件 `isinstance(x, bytes)`

  - L117 条件 `not size`

  - L119 条件 `large`

  - L121 条件 `status == 'OK'`

  - L122 条件 `raw is None`

  - L124 条件 `date`

  - L126 条件 `large and row['classification'] != 'security_notice'`

  - L128 条件 `rows`

  - L132 条件 `checkpoint['folder'] == 'INBOX'`

  - L133 条件 `checkpoint['backfill'] or reset`

  - L138 条件 `direction == 'sent'`

  - L145 条件 `direction == 'received'`

  - L147 条件 `direction == 'received'`

  - L147 条件 `direction == 'sent'`

  - L149 条件 `direction == 'received'`

  - L155 条件 `complete`

  - L168 条件 `not kind`

  - L170 条件 `kind == 'lead'`

  - L170 条件 `kind == 'customer'`

  - L171 条件 `kind == 'business_lead'`

  - L174 条件 `lead and row['message_id'] and (('ai_crm', 'write_own') in p.permissions or p.all('ai_crm', 'write'))`

  - L178 条件 `business_lead and row['message_id'] and (('crm', 'write_own') in p.permissions or p.all('crm', 'write'))`

  - L186 条件 `not (('ai_crm', 'write_own') in p.permissions or p.all('ai_crm', 'write'))`

  - L195 条件 `not sent`

  - L201 条件 `incoming`

  - L202 条件 `latest_reply`

  - L218 条件 `actor not in pilot_users()`

  - L228 条件 `not cur.fetchone()[0]`

  - L238 条件 `not checkpoints`

  - L244 条件 `authorize_mail(actor, 'read', fresh) != mailbox`

  - L249 条件 `authorize_mail(actor, 'read', fresh) != mailbox`

  - L252 捕获 `Exception`

  - L263 条件 `box`

  - L265 捕获 `Exception`

- 顺序约束或前置假设原文：

  - L72 `# Copies with the same message ID and same content coalesce only for statistics.`

  - L136 `# Mail evidence does not create or update sales records.`

  - L197 `# Only a reply to the latest outgoing thread cancels its reminder.`

  - L224 `# Session advisory lock: independent of commits; prevents concurrent scans for this mailbox.`

  - L250 `# Business matching and follow-up transitions require explicit separate actions.`

### `app/mail/idle.py`

- 消费：白名单账号、文件夹、停止事件、IMAP IDLE 通知及同步结果。

- 生产：监听线程、唤醒同步、状态日志，并在成功同步后调用后续处理。

- 定义：

  - L17 `report(event, actor, **fields)`

  - L23 `open_idle(actor)`

  - L39 `notify(responses, pending)`

  - L48 `listen(actor, folder, pending, stop)`

  - L79 `sync_pending(actor, pending, stop)`

  - L123 `run(users, stop)`

- 分支触发条件（源码条件逐项列出，else 为相应条件不成立，异常处理按捕获类型）：

  - L24 条件 `actor not in pilot_users()`

  - L28 条件 `env['WECOM_MAIL_USERNAME'] != address`

  - L34 条件 `not box.has_capability('IDLE')`

  - L42 条件 `row and row[0] == b'BYE'`

  - L44 条件 `len(row) > 1 and row[1] in (b'EXISTS', b'RECENT')`

  - L49 条件 `not stop.is_set()`

  - L54 条件 `not stop.is_set()`

  - L59 条件 `first`

  - L64 条件 `not stop.is_set() and time.monotonic() < until`

  - L67 条件 `not responses`

  - L74 捕获 `Exception`

  - L80 条件 `not stop.is_set()`

  - L83 条件 `stop.is_set()`

  - L92 条件 `status == 'ok'`

  - L96 条件 `intake.get('counts')`

  - L97 条件 `intake.get('has_more') and any((intake.get('counts', {}).get(state) for state in ('linked', 'excluded', 'needs_review')))`

  - L99 捕获 `Exception`

  - L103 条件 `count`

  - L104 捕获 `Exception`

  - L108 条件 `projected.get('counts')`

  - L109 捕获 `Exception`

  - L110 条件 `status != 'ok'`

  - L113 条件 `processed >= 100`

  - L117 捕获 `Exception`

  - L135 条件 `not stop.wait(1)`

  - L136 条件 `any((not thread.is_alive() for thread in threads))`

- 顺序约束或前置假设原文：

  - L18 `# Call sites pass only fixed status/count fields, never server text or credentials.`

  - L55 `# Recheck revocation at each renewal; sync_user rechecks before writing.`

  - L68 `# Some socket EOFs surface as an empty response in IMAPClient.`

  - L69 `# Avoid a hot loop until renewal detects the broken connection.`

  - L81 `# This waits for local notifications, not a query to the mail server.`

  - L114 `# Each folder fetches at most 100 rows; drain possible backlog without`

  - L115 `# waiting for another EXISTS notification. One empty pass is harmless.`

### 本批文件里我没把握的地方

- 静态源码无法验证服务器实际加载版本、邮箱能力、账号权限或 SMTP/IMAP 线上返回。

- 逐项分支以显式条件、条件表达式和异常捕获为范围，布尔短路未逐操作数拆分。

- 模型输入由上游产生，本组内部根据字段、授权和运行状态分流；上游如何选择动作需结合第一组和实际调用核验。

## 第四组：线索、邮件跟进与企微同步

### 1. app/leads/service.py

- **定义**：`LeadAction`；`name_key`、`registration`；`LeadService.__init__`、`authorize`、`handle`、`confirm`。
- **消费**：可信 principal、结构化线索动作及字段、确认凭证、可注入 Store 和身份加载器。公司名归一用于匹配，注册参数经过边界与格式验证。
- **生产**：搜索结果、登记和转化预览、确认后的 Store 写入结果。服务层通过 Store 间接读写 PG。
- **分支**：按动作选择查询、登记、核实重复或转化；分别检查资源读写和销售身份。确认按凭证类型选择登记或转化，重载身份；无权、资料不合法、状态异常走拒绝分支。动作与参数可来自模型，身份和确认校验由代码执行。

### 2. app/leads/store.py

- **定义**：`IntakeConflictError.__init__`、`duplicate_notice`、`exact_duplicate_notices`、`fuzzy_candidates`、`registration_lock`、`decide`、`canonical`、`own_lead`、`find_matches`（局部 `history_block`）、`message_identity`、`guard_customer_intake`；`LeadStore.search`、`propose_registration`、`confirm_duplicate`、`confirm_registration`、`ensure`、`_ensure`、`_snapshot`、`propose_conversion`、`convert`。
- **消费**：PG 游标/连接、可信身份与权限、公司名、邮箱、域名、已有对象、邮件关联、确认摘要。
- **生产**：匹配和有限的重复提示，登记预览、线索与联系人写入、转化与关联记录、审计。锁内确认，已保存结果可复用。
- **分支**：精确匹配和模糊候选分开；公邮域名不当作公司域名；筛选来源检查归属、禁联及授权；候选歧义或历史归属/对象冲突给待核对；未关联历史提示与真实目标冲突区分。已有线索或客户按 canonical 解析，匹配数不唯一、禁联、归属不符或身份依据不够时不自动重用。登记区分新建、已有线索、已有客户、待核实；确认校验所属人、映射、时效与快照；转化检查有效、禁联和联系人。
- **原文**：36 行 `# A narrow registration-only disclosure, not a cross-owner detail/search API.`；197 行 `# Only minimal conflict evidence, never another mailbox's subject or body.`；215 行 `# cross-owner grants; never infer admin authority from account names.`

### 3. app/mail/sales_intake.py

- **定义**：`existing_target_problem`、`assess_sales_mail`（局部 `result`）；`SalesMailRepository.reconcile/retry/status/rows/process`；`sync_sales_mail`。
- **消费**：同步邮件、本人邮箱授权、CRM 销售映射、启用标记/白名单、带时区起点、内部域名和产品关键词。
- **生产**：判定与原因、本人状态/计数；执行时可登记或关联线索并写处理版本；重新排队指定邮件，补对账回复。
- **分支**：通知/广告/退信/自动回复、非外发、内部邮件和采购方等排除；正文不完整、发件身份不符、转发、多收件人、多公司、销售角色或产品证据不足进入核对。已有对象必须通过禁联、名称、邮箱与权限检查。没有唯一主体或初始负责人冲突不自动写；既有处理版本复用。开关关闭/不在白名单直接返回；状态、重试、预览、实际写入分开；单封异常及关联补查异常各自报告。分类是代码规则。
- **原文**：124 行 `# unattended worker must not choose between initial owners.`

### 4. app/mail/followup.py

- **定义**：`D4_DAYS`、`D10_DAYS`、`PAUSE_DAYS`、`ACTIONS`；`_company_names`、`_stage_for`、`refresh_followups`、`due_briefs`、`mark_briefed`、`list_followups`、`sales_brief`、`admin_summary`。
- **消费**：现场同步的实发邮件、收件地址、最新 Message-ID、回复 refs 和时间、批次公司名、当前时间。
- **生产**：更新 PG 跟进状态、查询待提醒记录、标记提醒时间、生成销售提示和管理员汇总文字。
- **分支**：有回复关闭；无回复按 30/10/4 天优先级暂停或到期，其他为已发。仅有发信标识时查关联回复，排除自动回复和失败通知；状态变化清空上次提醒标记；无到期记录时汇总为空。
- **原文**：3–4 行 `Only live-synced outbound sends open follow-ups; backfilled history never` / `triggers an overdue reminder (matches the existing sync convention).`

### 5. app/mail/engagement.py

- **定义**：`EXCLUDED`；`metadata`、`business`、`excluded`、`identity`、`summarize`、`own_stats`。
- **消费**：本人身份、邮箱、统计天数、邮件元数据/分类/方向/线程、发送动作。
- **生产**：发信、去重联系人、非自动/确认人工回复、自动回复、退信及比率；单列 SMTP 状态计数。只读 PG。
- **分支**：非字典元数据回落空；排除安全、广告及标记排除邮件；去重标识优先逻辑键、再 Message-ID、再 UID。仅实际发送的业务邮件进入分母；入站按同操作者和邮箱的 refs 关联，退信单列，其他回复还核对发送地址。人工确认与非自动分开，净分母只扣硬退信；分母为空返回空比率。天数非法或记录超限拒绝。
- **原文**：1 行 `Owner-scoped outreach evidence; non-auto receipt is not confirmed human intent.`

### 6. app/mail/crm_projection.py

- **定义**：`project`；`WeComMailSink.__init__/values/lookup/write/verify`；`ProjectionRepository.associate/rows/guard/save/uncertain`；`sync_mail_crm`。
- **消费**：真实邮件正文/分类/目标、PG 环境标识、企微应用鉴权与表字段、负责人映射、同步开关/白名单/起点及资源权限。
- **生产**：稳定同步键及字段值、按需邮件关联、企微新增或更新、读回核实、PG 同步结果或待核对状态。
- **分支**：非业务、安全邮件、正文截断、关联缺失或歧义排除；表鉴权、行权限确认、字段映射、正文容量及负责人缺失时拒绝。缺业务目标时尝试现有证据；归属和邮箱权限变化拒绝。远端多条匹配或上次结果未知而查不到时转人工核实；有记录更新，无则新增；读回不一致保留不确定结果。
- **原文**：39 行 `if os.getenv('UTIDE_MAIL_CRM_ROW_PERMISSIONS_VERIFIED')!='1':raise ValueError('mail_crm_row_permissions_not_verified')`；88 行 `if since.tzinfo is None:raise ValueError('CRM since requires timezone')`。

### 7. app/wecom_client.py

- **定义**：`send_add_record`、`send_update_record`、`_get_access_token`、`_plain_text_cell_value`、`WeComAPIError`（`__init__`）、`WeComReadError`、`_safe_errcode`、`_cell_value`、`_smartsheet_post`、`list_smartsheet_sheets`、`list_smartsheet_fields`、`add_smartsheet_records`、`add_smartsheet_record`、`update_smartsheet_records`、`update_smartsheet_record`、`delete_smartsheet_records`、`query_smartsheet_records`、`find_smartsheet_records_by_text_field`、`list_smartsheet_records`。
- **消费**：Webhook URL 或企业鉴权、文档/子表/字段/记录 ID、字段值、分页与筛选参数。
- **生产**：企微 HTTP 查询、增加、更新和删除；记录 ID、记录与字段数据、标准化单元格或安全错误。
- **分支**：Webhook 与 OpenAPI 分开；鉴权缓存与请求、响应状态和业务错误码分别处理；文本与结构化单元格按形状转换；单条包装批量；分页根据返回继续条件；文本搜索仍核对结果值。

### 8. app/sync_engine.py

- **定义**：`_env_bool`、`build_wecom_values`、`mark_synced`、`mark_failed`、`_sync_records`、`get_pending_customers`、`sync_customers`、`get_pending_contacts`、`_validate_contact`、`sync_contacts`、`get_pending_opportunities`、`_validate_opportunity`、`sync_opportunities`、`get_pending_sales_activities`、`get_sales_activity_by_code`、`_validate_sales_activity`、`sync_sales_activities`、`_validate_related_customers`、`sync_sales_activity_by_code`、`get_pending_lead_signals`、`sync_lead_signals`、`get_pending_intelligence_runs`、`sync_intelligence_runs`、`get_pending_lead_screening_results`、`sync_lead_screening_results`、`sync_candidate_screening_results`、`get_pending_fda_503b_facilities`、`sync_fda_503b_facilities`、`sync_fda_503b_leads`。
- **消费**：PG 待同步数据、字段映射与类型、企微 URL/配置、记录编号、关联客户远端 ID、同步标志。
- **生产**：企微单元格值与记录写入、PG 同步 ID/状态/错误、专项同步结果。
- **分支**：按类型转换文本、选项、日期、数值、人员及关联；字段缺值与非法值各有处理。按无远端 ID、待同步/失败或本地更新选择记录；关联字段未满足时跳过或记错。已有远端 ID 更新；新增前先落不确定标志；未知新增结果不盲重试；成功/失败分别落状态。情报、筛选和 FDA 路径另按配置、目标范围与执行开关分支。
- **原文**：370–371 行 `# Commit the uncertainty marker BEFORE HTTP. A crash after this point` / `# must not turn into a second remote creation on the next scheduler run.`

### 9. run_sync.py

- **定义**：`CUSTOMERS_WEBHOOK_URL`、`CONTACTS_WEBHOOK_URL`、`OPPORTUNITIES_WEBHOOK_URL`、`SALES_ACTIVITIES_WEBHOOK_URL`；`main`。
- **消费**：dotenv 和四个 `WECOM_*_WEBHOOK_URL` 环境变量、PG 连接。
- **生产**：依次调用客户、联系人、商机、活动的同步函数，外部请求和状态更新由同步引擎执行。
- **分支**：仅作为脚本运行才自动调用 `main`。函数内按固定顺序，不含模型判断。
- **原文**：34–35 行 `# 顺序非常重要：` / `# Customers必须先于Contacts`。

### 10. scheduler_service.py

- **定义**：`UTF8FileHandler.emit`、`UnicodeLoggerWriter.write/flush`；`clean_old_logs`、`sync_job`、`_database_snapshot`、`intelligence_job`、`load_email_monitor_state`、`save_email_monitor_state`、`admin_userids`、`queue_notification`、`queue_bot_notification`、`email_reply_monitor_job`、`notify_monitor_failure`、`mail_followup_job`、`_intelligence_hours`、`build_scheduler`、`main`。
- **消费**：环境及 CLI 模式、日志和状态目录、数据库、同步与情报程序、收件人配置和邮件跟进结果。
- **生产**：APScheduler 定时作业、日志清理、状态文件、通知队列条目、调用同步和情报入口。
- **分支**：日志异常兜底；按保留时间和尺寸清理；同步/情报异常独立记录；监控状态缺失或损坏时回落；无收件人跳过；技术与业务通知分路；监控发生变化才通知，重复故障指纹抑制；有跟进汇总才入队；非法小时/模式拒绝；全量与仅情报模式注册不同任务。
- **原文**：288–289 行 `def build_scheduler(mode="all"):` / `if mode not in ("all", "intelligence"):`。

### 本批文件里我没把握的地方

- 上述为本地源码证据。无法仅凭本组确定正式环境启用了哪些调度、Webhook、OpenAPI 权限和白名单。
- 同步引擎逐字段转换及独立远端接口的所有异常分支尚未完整逐条展开；线索模块的约束摘录也不是所有注释或报错的穷举。
- 部分模块无明确顺序注释，实际调用顺序及授权前提还依赖本组之外的路由、迁移和部署配置。

## 第五组 文件、调查与批量邮件

### app/document_files.py
- 定义：FileField、FileAction、save、FileService（__init__、directory、metadata、upload、parse、handle）。
- 消费：可信主体、文件名及字节、文件 ID、解析模式、页码与引用核对字段、存储目录、解析器、调度器和主体加载器。
- 生产：文件和元数据、解析结果、分页文本或引用核对结果。核对仅比较原文子串。业务写入标记为 false。
- 分支：缺身份、过大/空文件、PDF 魔数不符、Office ZIP 损坏、成员超限、结构不符或含实体声明时拒绝。无元数据或符号链接返回 404，过期返回 410。解析锁已存在则返回，非待解析且非升级则跳过；身份变化、响应结构错误和解析异常分别进入失败处理。read 可启动解析或升级 structured 并有限等待；inspect 或未就绪只返状态；verify 校验块、引文和值；普通 read 分页。
- 原文（107）：`# Recheck identity before persisting results of a long conversion.`

### app/document_parsers.py
- 定义：project_docling（内部 add、add_table、visit）、docling_parse、parse_document。
- 消费：Docling 文档结构和引用、文件路径、类型、解析模式、UTIDE_DOCUMENT_SERVICE_URL 和服务配置。
- 生产：文本块、表格行、位置与警告；可启动原生 PDF 子进程或向文档服务上传文件。
- 分支：空文本跳过，块数或字符达到上限截断；表格有表头时带表头组织行。引用重复、超量或格式无效跳过，缺正文引用时扫描来源数组，无内容加警告。服务 URL 非法、非 200、响应超限、状态或文档无效拒绝；部分成功加警告。非 structured PDF 先尝试原生解析，有块且无需 OCR 即返回；其他情况按服务配置决定回退或报错。
- 原文（73）：`# Some service versions omit body refs. Preserve their source arrays in that case.` （89）：`# Only upload bytes to the operator-configured service. No user-supplied source URLs.`

### app/company_research.py
- 定义：CompanyTarget（target）、ResearchStep、CompanyRequest、targets_key、CompanyResearchStore（start、get、find_batch、lock、set_state、set_item）、schedule_job（work）、run_job（investigate）、job_state、handle_company_research。
- 消费：可信用户、公司名/官网/国家/岗位/业务目的或本人批次、任务 ID、轮次与模型评估、分页和等待参数、PG 和执行器。
- 生产：PG 任务和逐项状态、后台调度、调查证据/进度、任务重用或拒绝结果。
- 分支：非法官网或目标缺失拒绝；有活动任务拒绝新的并发任务，既有匹配任务可复用；非本人任务、锁不可得、状态/字段非法拒绝。调度去重；worker 只处理 queued/running，重查身份，单项异常记失败，锁冲突不改失败。start 要求公司或批次二选一并去重；step 要求唯一且归属本任务的条目，轮次由评估结果推进；status 分页，等待审核项可读取证据。含未完成项时聚合为 running。
- 原文（177）：`# A lock held by another worker must not change its job to failed.`

### app/research_runner.py
- 定义：cache_paths、review_company_research、read_company_research、run_company_research（authorize、tool）。
- 消费：私有根目录、用户、任务/行标识、公司目标、任务类别、轮次与评估、证据分页。
- 生产：作用域内 checkpoint 和证据、向 Node 运行器提交调查动作、诊断指标或失败结果。
- 分支：调用前重查用户身份；超大输出或非对象拒绝，子进程错误、超时、身份异常返回失败。读取与审核分别委托质量状态机，模型评估来自上游。
- 前置原文（46）：`if not principal or principal.userid!=actor:raise PermissionError('identity_changed')`

### app/research_quality.py
- 定义：Citation、Identity、Fact、Contact、Person、Assessment（bounded_text）、normalize、validated_evidence（sourced）、target_context、load_state、save_state、packet、review_documents、finish、research_stage、review_research。
- 消费：目标、模型评估与后续计划、来源文本/链接、轮次、checkpoint、工具和身份回调。
- 生产：核验后的事实和联系人、缺项、分页证据、下一轮计划、终态和持久化游标。
- 分支：计划过长拒绝；公司声称匹配但出处/域名不能支持时降为未解决；人员姓名职位要见引文，前任排除，特定业务且未指定岗位时排除销售市场；联系方式须有来源和对应人名，公共邮箱及不合法地址/电话过滤。状态键变化拒绝；未有 checkpoint 的读返回空；已有结果或待审核直接返回。单轮最多计划两次搜索和四个已发现 URL，跳过已记录游标，来源按 URL 替换或限量追加。模型审核重复提交复用，错误轮次拒绝；三轮上限、无计划或无许可链接结束，否则排队。
- 原文（83）：`# Obvious negative evidence must override a model's relevance label.` （178）：`Execute ONE bounded stage. OpenClaw supplies subsequent plans; no backend model.` （213）：`Validate OpenClaw findings and persist the next plan, with idempotent round tokens.`

### app/search/aliyun.py
- 定义：DEFAULT_ENDPOINT、SearchNotConfigured、AliyunWebSearch（__init__、configured、search、_normalize）。
- 消费：显式密钥/端点或 ALIYUN_SEARCH_API_KEY、ALIYUN_SEARCH_ENDPOINT、ALIYUN_SEARCH_ENGINE，搜索词和数量。
- 生产：Bearer 鉴权 POST，返回标题、URL、最长 1200 字符摘要和来源。HTTP 错误向上抛。
- 分支：缺密钥报错；数量限制为 1–10；引擎默认 LiteAdvanced。归一时按 result/data/原对象、各候选列表字段及标题/链接/摘要别名回退。
- 前置原文（26）：`if not self.api_key:`；异常消息要求配置 `ALIYUN_SEARCH_API_KEY`（28）。未见函数间调用顺序注释。

### app/mail/research.py
- 定义：ResearchAction、run_scoped_research、_run_node、run_scoped_batch_research、_schedule（run）、_company_key、_run_batch（investigate）、_batch_status、handle_research、compose_company_query、generation_evidence、unified_batch_evidence。
- 消费：邮件身份/邮箱、本人名单与行 ID、搜索词/URL、批次和检查点、Node 配置及研究存储。
- 生产：Node 工具调用、限定证据、持久化逐行和任务状态、后台调度、分页和脱敏指标；供邮件生成读取证据。
- 分支：摘要先取现成证据/检查点；超限、非法结果、进程异常或超时报失败。调度去重、终态退出，待处理行按公司键归组；调查前复核身份及邮箱，失败按行记，聚合完成/部分/失败。搜索、抓取、摘要只接受各自字段；批次启动和状态按本人归属执行。无公司名阻止搜索。生成前没有研究可返回空；统一调查存在但行未完成时阻止当作已审核资料。
- 原文（119–120）：`# A process restart releases the advisory lock; unfinished rows are safe to resume` / `# because the IQS budget ledger is persistent and marks interrupted calls consumed.` （227）：`# No prior research is a legitimate sparse-evidence writing task; no Node call needed.`

### app/mail/research_store.py
- 定义：ResearchStore（lock、start_or_get、get、set_job、set_item）。
- 消费：用户、邮箱、名单、批次与条目 ID、状态、证据和错误。
- 生产：PG 会话 advisory lock，插入/读取任务和条目，更新状态及证据；退出时解锁。
- 分支：锁未获拒绝；名单不属于本人或任务不存在返回 404；已存在任务返回复用；非法批次 UUID 返回 400；非法状态或更新目标不存在拒绝。
- 前置原文（30）：`if not cur.fetchone(): raise HTTPException(404,'未找到本人名单批次')`；未见额外调用顺序注释。

### app/mail/batch.py
- 定义：ItemVersion、BatchAction、binding_fingerprint、BatchService（__init__、authorize、fresh、upload、handle、status、edit_saved、generate、review、check_grant、confirm、save）。
- 消费：可信用户与邮箱、XLSX、批次动作、选中条目与版本、研究证据、生成器、保存授权及附件 ID。
- 生产：名单记录、分页和状态、生成建议、审核快照、确认凭证和后台任务；通过邮箱服务保存/修改草稿。
- 分支：上传可按 CRM 读权限补查重，失败不等同无重复。status 分页；edit/exclude 要求合法行和版本，已保存原稿仅可按原稿编辑；不明状态停止，pending 需安全取消。generate 校验选中集合和非保存状态；后台重验身份、跳过不合格行，历史 CRM 关联仍验证，新行使用邮箱路径。review 按版本、状态、授权任务、数量、附件范围及输出大小校验。no_save 仅展示；save 授权可直接安排保存；其余待显式确认。confirm 只接受 mb.，旧绑定/版本/期限变化拒绝。save 跳过已完成及结果不明行，已有动作必须匹配审核快照；中断保留状态，后续恢复核对，不盲目重写。
- 原文（153–154）：`# Workers take their own database-session lock, including with an inline executor.` / `# Never start them while this request still owns the same advisory lock.` （290）：`# A verified channel grant skips the separate confirmation round; nothing else does.` （364）：`# If a persisted action was claimed before a crash, only a later resume reconciles it.`

### app/mail/batch_generation.py
- 定义：REFERENCES、LOGGER、response_usage（get）、approved_facts、validate_text、generate_suggestion（capture）。
- 消费：名单行、允许的用量标记、批准的 Markdown 资料、模型客户端和 provider usage。
- 生产：模型生成的主题、正文、资料哈希，记录模型与用量指标；不直接写草稿。
- 分支：用量兼容字典/属性，仅保留非负整数；资料不存在或超长拒绝。主题/正文为空、长度超限、主题含换行/NUL 或正文含 NUL 时拒绝。模型返回时记录实际用量，未返回、无效结果和成功分别记；日志异常不改变生成结果。
- 原文（53）：`# Existing screening module validates model settings at import time; defer until generation.` （69–70）：`Do not write any signature; instead end the body with the exact placeholder line {{SIGNATURE}},` / `so the mailbox signature can be substituted at save time.`


### 第五组逐文件源码条件索引
按语法树列出显式条件与异常处理。未展开布尔短路的每一种组合。

#### app/document_files.py
模块级赋值：ROOT、POOL
- L49：`root is not None`
- L58：`not path.is_file() or path.is_symlink()`
- L60：`value.get('expires_at', 0) < time.time()`
- L65：`not actor`
- L66：`not isinstance(content, bytes) or not content or len(content) > 8 * 1024 * 1024`
- L69：`kind == 'pdf'`
- L70：`not content.startswith(b'%PDF-')`
- L71：`kind in ('docx', 'xlsx')`
- L75：`len(entries) > 1000 or sum((item.file_size for item in entries)) > 32 * 1024 * 1024 or len(set(archive.namelist())) != len(entries)`
- L77：`kind == 'docx'`
- L78：`required not in archive.namelist()`
- L80：`item.filename.endswith(('.xml', '.rels'))`
- L82：`b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper()`
- L83：`except zipfile.BadZipFile`
- L97：`except FileExistsError`
- L102：`meta['state'] != 'uploaded' and (not upgrading)`
- L105：`not principal or principal.userid != actor`
- L109：`not principal or principal.userid != actor`
- L110：`not isinstance(result, dict) or not isinstance(result.get('blocks'), list)`
- L114：`except Exception`
- L118：`str(error) in allowed`
- L124：`not actor`
- L127：`set(request) - allowed`
- L130：`data.action == 'read' and (meta['state'] == 'uploaded' or upgrading)`
- L134：`data.action == 'read' and meta['state'] in ('uploaded', 'processing') and (time.monotonic() < deadline)`
- L138：`data.action == 'inspect' or meta['state'] != 'ready'`
- L140：`data.action == 'verify'`
- L150：`data.offset + len(blocks) < len(result['blocks'])`

#### app/document_parsers.py
模块级赋值：ROOT、MAX_CHARS、MAX_BLOCKS
- L19：`not isinstance(text, str) or not text.strip()`
- L23：`len(blocks) >= MAX_BLOCKS or chars + len(chunk) > MAX_CHARS`
- L24：`'content_limit' not in warnings`
- L26：`len(parts) == 1`
- L33：`not cells`
- L39：`row == 1`
- L40：`text`
- L44：`headers`
- L50：`not text`
- L52：`name`
- L53：`not values`
- L57：`reference in visited or len(visited) > 10000`
- L62：`except (KeyError, ValueError, IndexError, TypeError)`
- L65：`prov and isinstance(prov[0], dict)`
- L67：`collection == 'tables'`
- L70：`isinstance(child, dict) and isinstance(child.get('$ref'), str)`
- L72：`isinstance(child, dict) and isinstance(child.get('$ref'), str)`
- L74：`not blocks`
- L77：`not blocks`
- L84：`parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment`
- L88：`key`
- L96：`response.status_code != 200`
- L100：`size > 8 * 1024 * 1024`
- L103：`value.get('status') not in ('success', 'partial_success')`
- L105：`not isinstance(document, dict)`
- L107：`value.get('status') == 'partial_success'`
- L112：`kind == 'pdf' and mode != 'structured'`
- L117：`result.returncode or len(result.stdout) > 4 * 1024 * 1024`
- L119：`value.get('blocks') and (not value.get('needs_ocr'))`
- L120：`not os.getenv('UTIDE_DOCUMENT_SERVICE_URL')`
- L122：`except (OSError, ValueError, subprocess.TimeoutExpired)`
- L123：`not os.getenv('UTIDE_DOCUMENT_SERVICE_URL')`

#### app/company_research.py
模块级赋值：_scheduled、_rerun、_gate
- L38：`any((len(role) > 120 for role in self.target_roles))`
- L39：`self.website`
- L40：`'://' in self.website`
- L41：`parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password`
- L44：`not self.company_name`
- L45：`not self.company_name`
- L81：`active`
- L86：`row`
- L93：`not row`
- L101：`row`
- L108：`not acquired`
- L112：`state not in {'queued', 'running', 'completed', 'partial', 'failed'}`
- L117：`result.rowcount != 1`
- L119：`not set(values) <= {'state', 'evidence', 'error', 'metrics'}`
- L125：`result.rowcount != 1`
- L134：`key in _scheduled`
- L145：`again`
- L147：`except Exception`
- L156：`current['state'] not in ('queued', 'running')`
- L161：`not principal or principal.userid != actor`
- L164：`result.get('awaiting_review')`
- L164：`result.get('success')`
- L164：`result.get('error') in ('no_exact_company_match', 'company_identity_unresolved')`
- L168：`except Exception`
- L176：`except Exception`
- L182：`any((value in ('queued', 'running', 'awaiting_review') for value in states))`
- L183：`states and all((value == 'failed' for value in states))`
- L183：`'failed' in states`
- L187：`not getattr(principal, 'userid', None)`
- L189：`data.action == 'company_start'`
- L190：`set(request) - {'action', 'companies', 'batch_id'} or bool(data.companies) == bool(data.batch_id)`
- L191：`data.batch_id`
- L196：`key == 'target_roles'`
- L198：`not data.companies`
- L202：`data.batch_id`
- L204：`key not in seen`
- L206：`job['state'] in ('queued', 'running')`
- L209：`data.action == 'company_step'`
- L210：`set(request) - {'action', 'job_id', 'steps'} or not data.job_id or (not data.steps)`
- L211：`len({step.item_id for step in data.steps}) != len(data.steps)`
- L215：`any((step.item_id not in by_id for step in data.steps))`
- L221：`except ValueError`
- L224：`result.get('queued')`
- L224：`result.get('awaiting_review')`
- L224：`result.get('success')`
- L229：`any((item['state'] == 'queued' for item in latest['items']))`
- L234：`set(request) - {'action', 'job_id', 'offset', 'limit', 'wait_seconds', 'document_offset', 'document_limit'} or not data.job_id`
- L237：`data.wait_seconds and any((item['state'] in ('queued', 'running') for item in job['items'])) and (time.monotonic() < deadline)`
- L242：`row['state'] == 'awaiting_review'`
- L244：`result`
- L246：`created`
- L249：`data.offset + len(rows) < len(job['items'])`

#### app/research_runner.py
模块级赋值：ROOT、JOB_POOL、COMPANY_WORKERS、LOGGER、LOGGER.propagate
- L16：`not LOGGER.handlers`
- L46：`not principal or principal.userid != actor`
- L51：`len(result.stdout) > 220000`
- L53：`not isinstance(value, dict)`
- L58：`except (OSError, ValueError, PermissionError, subprocess.TimeoutExpired)`

#### app/research_quality.py
模块级赋值：POLICY_VERSION
- L54：`any((len(item) > 2000 for item in items))`
- L68：`value.identity.status == 'matched'`
- L73：`not sourced(value.identity) or not linked`
- L75：`provided and urlsplit(provided).hostname.removeprefix('www.') != (host or '').removeprefix('www.')`
- L80：`matched`
- L82：`not sourced(person) or normalize(person.name) not in quote or normalize(person.role) not in quote`
- L84：`re.search('\\b(former|previously|ex-)\\b|曾任|前任', quote)`
- L85：`re.search('原料|多肽|peptide|ingredient', target.get('business_purpose', ''), re.I) and (not target.get('target_roles'))`
- L86：`re.search('\\bsales\\b|marketing|销售|市场', person.role, re.I)`
- L90：`not sourced(contact) or normalize(contact.value) not in text or normalize(person.name) not in text`
- L91：`contact.kind == 'email'`
- L92：`not re.fullmatch('[^\\s<>@]+@[^\\s<>@]+\\.[^\\s<>@]+', contact.value)`
- L93：`re.match('^(info|sales|support|contact|hello|customerservice)@', contact.value, re.I)`
- L94：`not 7 <= len(re.sub('\\D', '', contact.value)) <= 20`
- L99：`not matched`
- L100：`not facts`
- L101：`not people`
- L102：`not channels`
- L111：`matched`
- L112：`people`
- L117：`key == 'target_roles'`
- L117：`key == 'target_roles'`
- L124：`checkpoint.exists()`
- L126：`state.get('key') != key`
- L129：`target['website']`
- L130：`target['website']`
- L145：`warnings`
- L146：`state['phase'] == 'awaiting_review'`
- L152：`next_offset < len(state['documents'])`
- L162：`not checkpoint.exists()`
- L171：`not result['success']`
- L181：`state.get('result')`
- L182：`state['phase'] == 'awaiting_review'`
- L183：`state['round'] >= 3`
- L187：`target['website']`
- L193：`index < state.get('cursor', 0)`
- L199：`not isinstance(doc, dict) or not isinstance(doc.get('text'), str) or (not doc.get('url'))`
- L203：`previous is not None`
- L204：`len(state['documents']) < 24`
- L217：`state.get('last_submission') == submission`
- L219：`state['phase'] != 'awaiting_review' or state['round'] != round_number`
- L222：`state['round'] >= 3`
- L223：`not value.next_queries and (not value.next_urls)`
- L224：`state['evidence']['people']`
- L229：`not value.next_queries and (not urls)`

#### app/search/aliyun.py
模块级赋值：DEFAULT_ENDPOINT
- L26：`not self.api_key`

#### app/mail/research.py
模块级赋值：ROOT、LOGGER、LOGGER.propagate、_scheduled、_scheduled_lock
- L21：`not LOGGER.handlers`
- L41：`operation == 'summary'`
- L43：`evidence is not None`
- L45：`checkpoint.exists()`
- L58：`len(result.stdout) > 60000`
- L60：`not isinstance(value, dict)`
- L61：`except (OSError, ValueError, subprocess.TimeoutExpired)`
- L78：`len(result.stdout) > 60000`
- L80：`not isinstance(value, dict)`
- L82：`except (OSError, ValueError, subprocess.TimeoutExpired)`
- L97：`job_id in _scheduled`
- L118：`job['state'] in ('completed', 'partial', 'failed')`
- L123：`row['state'] in ('queued', 'running')`
- L132：`not p or p.userid != actor or batch_service.authorize(p, False) != address`
- L136：`key == 'target_roles'`
- L136：`key == 'target_roles'`
- L139：`result.get('success')`
- L139：`result.get('error') in ('no_exact_company_match', 'company_identity_unresolved')`
- L140：`state == 'completed'`
- L140：`state == 'not_found'`
- L144：`except Exception`
- L147：`except Exception`
- L150：`representatives`
- L155：`future.result() == 'failed'`
- L156：`except Exception`
- L161：`not states or all((state in terminal for state in states))`
- L162：`failures == 0`
- L162：`any((x in ('completed', 'not_found') for x in states))`
- L165：`except Exception`
- L168：`except Exception`
- L181：`offset + len(rows) < len(job['items'])`
- L188：`data.action in ('search', 'fetch', 'summary') and data.item_id is None`
- L189：`data.action == 'search' and (not data.query.strip() or data.url)`
- L190：`data.action == 'fetch' and (not data.url.strip() or data.query)`
- L191：`data.action == 'summary' and (data.query or data.url)`
- L195：`set(request) - allowed`
- L198：`data.action in ('batch_start', 'batch_status')`
- L199：`data.action == 'batch_start'`
- L205：`job`
- L212：`item is None`
- L213：`not item['input'].get('company_name', '').strip()`
- L214：`data.action == 'search'`
- L222：`not company`
- L223：`norm(company) in norm(query)`
- L229：`not directory.exists()`
- L231：`not result.get('success')`
- L239：`not directory.exists()`
- L241：`not job`
- L242：`key == 'target_roles'`
- L246：`not row`
- L247：`row['state'] != 'completed'`

#### app/mail/research_store.py
模块级赋值：
- L20：`not acquired`
- L23：`acquired`
- L30：`not cur.fetchone()`
- L33：`job`
- L40：`name`
- L41：`name`
- L48：`except (ValueError, TypeError, AttributeError)`
- L54：`not job`
- L65：`state not in {'queued', 'running', 'completed', 'partial', 'failed'}`
- L70：`cur.rowcount != 1`
- L73：`state not in {'queued', 'running', 'completed', 'not_found', 'skipped', 'failed'}`
- L78：`evidence is not None`
- L79：`cur.rowcount != 1`

#### app/mail/batch.py
模块级赋值：POOL、LABELS
- L70：`write`
- L74：`p.userid != actor or self.authorize(p, True) != address`
- L81：`p.salesperson_id and (('crm', 'read_own') in p.permissions or p.all('crm', 'read'))`
- L85：`except Exception`
- L88：`crm_checked`
- L92：`except Exception`
- L108：`set(request) - allowed`
- L112：`data.action == 'status'`
- L115：`data.action in ('edit', 'exclude')`
- L119：`not row or (not row['body'] and (data.action != 'edit' or row['state'] not in ('ready', 'failed')))`
- L121：`row.get('action_id')`
- L123：`not linked or linked['state'] in ('missing', 'ambiguous', 'creating', 'outcome_unknown')`
- L125：`linked['state'] == 'draft_created'`
- L126：`data.action != 'edit'`
- L129：`action['state'] in ('creating', 'outcome_unknown', 'draft_created')`
- L131：`action['state'] == 'pending'`
- L132：`not self.pilot.store.cancel_pending(p, address, row['action_id'])`
- L134：`data.action == 'exclude'`
- L135：`data.revision`
- L136：`data.attachment_ids is not None`
- L139：`data.action == 'review'`
- L140：`data.action == 'resume'`
- L141：`batch['state'] != 'saving'`
- L147：`not ids or len(set(ids)) != len(ids) or (not set(ids).issubset({i['id'] for i in batch['items']}))`
- L149：`batch['state'] == 'saving'`
- L161：`ids`
- L165：`row.get('action_id')`
- L168：`linked['state'] == 'draft_created'`
- L176：`row.get('draft_state') in ('ambiguous', 'missing', 'creating', 'outcome_unknown', 'cancelled')`
- L181：`offset + len(rows) < len(batch['items'])`
- L185：`batch['state'] in ('generating', 'saving')`
- L187：`data.version != expected`
- L192：`data.attachment_ids is not None`
- L193：`data.revision`
- L194：`grant and grant.get('intent') == 'no_save'`
- L195：`grant and grant.get('intent') == 'save'`
- L199：`result.get('state') == 'draft_created'`
- L203：`not saved`
- L208：`except Exception`
- L217：`batch['state'] == 'saving'`
- L223：`row['id'] not in ids or (row['state'] not in ('ready', 'failed', 'generating') and (not legacy_missing_email))`
- L225：`legacy_missing_email`
- L227：`row.get('action_id')`
- L229：`old['state'] in ('creating', 'outcome_unknown', 'draft_created')`
- L230：`old['state'] == 'draft_created'`
- L232：`old['state'] == 'pending' and (not self.pilot.store.cancel_pending(p, address, row['action_id']))`
- L238：`row.get('target_id')`
- L241：`self.generator is generate_suggestion`
- L251：`except Exception`
- L257：`batch['state'] == 'saving'`
- L258：`grant and (not grant.get('task', '').endswith(':' + str(batch['id'])))`
- L260：`not items or len({r.id for r in items}) != len(items)`
- L265：`not row or row['version'] != requested.version or row['state'] != 'suggested'`
- L269：`ids is None`
- L270：`ids is not None`
- L271：`row.get('target_id')`
- L278：`attachment_rows`
- L281：`len(preview.encode('utf-8')) > 16000`
- L285：`grant and grant.get('intent') == 'no_save'`
- L291：`grant and grant.get('intent') == 'save'`
- L293：`claimed`
- L301：`not batch.get('snapshot') or not batch.get('expires_at') or batch['expires_at'] <= datetime.now(timezone.utc)`
- L303：`self.authorize(p, True) != address or self.binding(p.userid) != batch['binding_hash']`
- L308：`not row or row['version'] != snap['version'] or row.get('target_id') != snap['payload'].get('target_id')`
- L312：`not token.startswith('mb.')`
- L316：`not batch`
- L320：`claimed`
- L327：`batch['state'] != 'saving'`
- L331：`row['state'] in ('draft_created', 'outcome_unknown')`
- L335：`row.get('action_id')`
- L337：`action['payload'] != snap['payload'] or action['target_hash'] != snap['target_hash']`
- L339：`action['state'] in ('creating', 'outcome_unknown', 'draft_created')`
- L340：`action['state'] == 'draft_created'`
- L341：`state == 'outcome_unknown'`
- L351：`not created and (str(action['id']) != expected_id or action['payload'] != snap['payload'] or action['target_hash'] != snap['target_hash'])`
- L359：`state == 'creating'`
- L360：`state == 'draft_created'`
- L363：`except Exception`

#### app/mail/batch_generation.py
模块级赋值：REFERENCES、LOGGER、LOGGER.propagate
- L14：`not LOGGER.handlers`
- L21：`isinstance(value, dict)`
- L27：`type(value) is int and value >= 0`
- L31：`type(value) is int and value >= 0`
- L38：`not files`
- L40：`len(content) > 80000`
- L45：`not isinstance(subject, str) or not isinstance(body, str) or (not subject.strip()) or (not body.strip())`
- L47：`len(subject) > 300 or len(body) > 30000 or any((c in subject for c in '\r\n\x00')) or ('\x00' in body)`
- L82：`except Exception`

### 本批文件里我没把握的地方
- Node 工具的实际搜索引擎、渲染和预算由组外运行器决定，不能把 AliyunWebSearch 的默认引擎当作所有调用的默认值。
- 无法仅凭本地源码确认服务器启用了哪套调查入口、文档服务或生成模型，也无法验证实际投递及恢复情况。
- 模型评估可通过引用核验，引用真实性及实体判定仍取决于来源和上游检索。



## 补充精读

### 三类候选文件路径索引

#### Prompt / system message 模板候选

- docs/handoff-prompt-crm-card-r12-20261103.md

- docs/handoff-prompt-crm-confirm-paging-20261102.md

- docs/handoff-prompt-send-auth-20261102.md

- docs/handoff-prompt-session-freshness-20261102.md

#### 规则、流程配置和常量候选

- AGENTS.md

- compose.dev.ecr.yml

- compose.dev.yml

- compose.mail-production.yml

- compose.mail-test.yml

- compose.research-quality.yml

- deploy/market-intelligence/compose.yaml

- docker-compose.external-db.yml

- docker-compose.intelligence.yml

- docker-compose.server-dual-network.yml

- docker-compose.server-network.yml

- docker-compose.yml

- docs/.obsidian/app.json

- docs/.obsidian/appearance.json

- docs/.obsidian/core-plugins.json

- docs/.obsidian/workspace.json

- docs/archive/2026-10-26/archive-manifest.json

- docs/archive/2026-10-26/merge-manifest.json

- docs/crm-unified-verification-20261103.json

- modules/wecom_entry/tests/fixtures/rules-server-20261024.md

- modules/wecom_entry/tests/fixtures/rules-v4.md

- modules/wecom_entry/tests/fixtures/rules-v5-expanded.md

- modules/wecom_entry/tests/fixtures/server-20261024/package.json

- modules/wecom_entry/tests/test_rules.py

- modules/wecom_entry/tools/install_rules.py

- openclaw-handoff/dual-agent.config.fragment.json

- openclaw-handoff/openclaw.config.sanitized.json

- openclaw-handoff/workspace/wecom-crm/AGENTS.md

- openclaw-handoff/workspace/wecom-crm/SOUL.md

- openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/sales-workflow.md

- package-lock.json

- package.json

- scripts/build_wecom_v5_compact_rules.py

- scripts/build_wecom_v5_rules_fix.py

- scripts/configure_mail_sending.py

- scripts/inspect_crm_rules_refresh.py

- scripts/prepare_openclaw_dual_config.py

- scripts/publish_crm_rules.py

- tests/test_crm_rule_release.py

- tests/test_mail_attachment_workflow.py

- tests/test_native_rules_refresh.mjs

- tests/test_openclaw_dual_config.py

- utide-crm-tools/openclaw.plugin.json

- utide-crm-tools/package-lock.json

- utide-crm-tools/package.json

- utide-crm-tools/tsconfig.json

- utide-crm-tools/vitest.config.ts

#### 超过 50 行且命中分支或异常关键字

- app/access_control.py

- app/agent/exhibitors.py

- app/agent/outreach.py

- app/agent/service.py

- app/api.py

- app/collectors/fda_503b.py

- app/company_research.py

- app/crm/batch.py

- app/crm/contacts.py

- app/crm/customers.py

- app/crm/identity_review.py

- app/crm/intake.py

- app/crm/operations.py

- app/crm/opportunities.py

- app/document_files.py

- app/document_parsers.py

- app/fda_lead_linking.py

- app/intelligence/cli_reader.py

- app/intelligence/collectors/clinical_trials.py

- app/intelligence/collectors/openfda/client.py

- app/intelligence/collectors/openfda/drugsfda.py

- app/intelligence/collectors/openfda/enforcement.py

- app/intelligence/collectors/openfda/label.py

- app/intelligence/collectors/openfda/ndc.py

- app/intelligence/collectors/openfda/orangebook.py

- app/intelligence/collectors/openfda/shortages.py

- app/intelligence/crm_sync.py

- app/intelligence/history.py

- app/intelligence/repository.py

- app/intelligence/runtime.py

- app/intelligence/scoped_writer.py

- app/intelligence/scopes.py

- app/intelligence/service.py

- app/leads/service.py

- app/leads/store.py

- app/mail/accounts.py

- app/mail/attachments.py

- app/mail/auto_save.py

- app/mail/batch.py

- app/mail/batch_generation.py

- app/mail/batch_preview.py

- app/mail/batch_store.py

- app/mail/batch_xlsx.py

- app/mail/cleanup.py

- app/mail/crm_projection.py

- app/mail/draft_html.py

- app/mail/draft_merge.py

- app/mail/draft_recovery.py

- app/mail/engagement.py

- app/mail/followup.py

- app/mail/idle.py

- app/mail/pilot.py

- app/mail/research.py

- app/mail/research_store.py

- app/mail/sales_intake.py

- app/mail/send_batch_store.py

- app/mail/sending.py

- app/mail/sending_batch.py

- app/mail/setup.py

- app/mail/setup_api.py

- app/mail/store.py

- app/mail/sync.py

- app/mappings/fda_503b_facilities.py

- app/mappings/lead_screening_results.py

- app/research_quality.py

- app/research_runner.py

- app/screening/candidate_screening_runner.py

- app/screening/lead_screening_runner.py

- app/search/aliyun.py

- app/sync_common.py

- app/sync_engine.py

- app/tools/intelligence.py

- app/wecom_client.py

- app/wecom_smartsheet_roundtrip_test.py

- archive/app/agent/ui.py

- archive/app/api_backup.py

- archive/app/sync_engine_old.py

- archive/app/wechat/wechat_doc_info_service.py

- archive/intelligence_service_fda_legacy.py

- archive/test_fda_service_legacy.py

- dev_supervisor.py

- mcp/crm_server.py

- modules/iqs_search/browserless.mjs

- modules/iqs_search/budget.mjs

- modules/iqs_search/budget.test.mjs

- modules/iqs_search/evidence.mjs

- modules/iqs_search/fetch.mjs

- modules/iqs_search/public-fetch.mjs

- modules/iqs_search/quality.test.mjs

- modules/iqs_search/runner.mjs

- modules/iqs_search/runner.test.mjs

- modules/iqs_search/search.mjs

- modules/iqs_search/task-scope.mjs

- modules/wecom_entry/runtime/attachment-order.mjs

- modules/wecom_entry/runtime/conversation-channel.mjs

- modules/wecom_entry/runtime/entry.mjs

- modules/wecom_entry/runtime/save-grant.mjs

- modules/wecom_entry/runtime/save-intent.mjs

- modules/wecom_entry/tests/fixtures/dispatch.mjs

- modules/wecom_entry/tests/test_mail_skills_install.py

- modules/wecom_entry/tests/test_patch.py

- modules/wecom_entry/tests/test_rules.py

- modules/wecom_entry/tests/test_task_boundary.mjs

- modules/wecom_entry/tools/install_mail_skills.py

- modules/wecom_entry/tools/install_rules.py

- modules/wecom_entry/tools/patch_channel.py

- notification-delivery.mjs

- openclaw-handoff/channel-ui/utide-mail-batch.mjs

- openclaw-handoff/channel-ui/utide-wecom-ui.mjs

- run_sync.py

- scheduler_service.py

- scripts/accept_crm_r13_2.py

- scripts/apc_poc.py

- scripts/apc_to_ai_leads.py

- scripts/apc_us_collector.py

- scripts/audit_crm_relationships.py

- scripts/audit_intelligence_runs.py

- scripts/backfill_ai_screening_status_wecom.py

- scripts/backfill_fda_503b_ai_leads.py

- scripts/backfill_linked_intelligence_runs.py

- scripts/backfill_screening_contacts_from_evidence.py

- scripts/backup_mail_sending_client.py

- scripts/batch_score_leads.py

- scripts/bind_mail_account.py

- scripts/build_company_research_release.py

- scripts/build_crm_r12_release.py

- scripts/build_crm_r13.py

- scripts/build_development_source_zip.py

- scripts/build_draft_identity_fix.py

- scripts/build_html_draft_fix.py

- scripts/build_intelligence_package.py

- scripts/build_live_draft_merge.py

- scripts/build_mail_acceptance_fix.py

- scripts/build_mail_conversation.py

- scripts/build_mail_html_browserless_release.py

- scripts/build_mail_optimization_candidate.py

- scripts/build_mail_optimization_v4.py

- scripts/build_mail_pilot_package.py

- scripts/build_mail_rehearsal_package.py

- scripts/build_mail_release_v5.py

- scripts/build_mail_send_auth_20261102.py

- scripts/build_mail_sending_release.py

- scripts/build_mail_signature_hotfix.py

- scripts/build_mail_tools_images.py

- scripts/build_mail_usage_compact.py

- scripts/build_shared_agent_isolation_package.py

- scripts/build_shared_crm_release.py

- scripts/build_unified_20261031.py

- scripts/build_unified_20261031_r10.py

- scripts/build_unified_20261031_r10_1.py

- scripts/build_unified_20261031_r7.py

- scripts/build_unified_20261031_r8.py

- scripts/build_unified_20261031_r9.py

- scripts/build_unified_mail_package.py

- scripts/build_wecom_task_display_fix.py

- scripts/build_wecom_v5_compact_rules.py

- scripts/build_wecom_v5_compat_fix.py

- scripts/cleanup_test_customers.py

- scripts/configure_mail_sending.py

- scripts/create_wecom_mail_drafts.py

- scripts/deploy_crm_r12_2.py

- scripts/deploy_crm_r13.py

- scripts/deploy_mail_release.py

- scripts/diagnose_batch_rejections.py

- scripts/diagnose_draft_identity.py

- scripts/diagnose_live_draft_headers.py

- scripts/diagnose_mail_acceptance.py

- scripts/diagnose_mail_confirmations.py

- scripts/diagnose_mail_draft_lookup.py

- scripts/diagnose_mail_exec.py

- scripts/diagnose_mail_token_root_cause.py

- scripts/diagnose_mail_usage.py

- scripts/diagnose_openclaw_session.mjs

- scripts/diagnose_research_cache.py

- scripts/diagnose_send_draft.py

- scripts/diagnose_send_grant.sh

- scripts/enable_mail_browserless.py

- scripts/enrich_company_contact_channels.py

- scripts/enrich_company_contacts.py

- scripts/enrich_company_websites.py

- scripts/generate_b_lead_email_drafts.py

- scripts/import_apc_candidates.py

- scripts/import_wecom_customer_snapshot.py

- scripts/import_wecom_email_signature.py

- scripts/install_compact_mail_skill.py

- scripts/install_mail_conversation.py

- scripts/install_mail_operations.py

- scripts/install_mail_sending_channel.py

- scripts/install_unified_channel.py

- scripts/install_wecom_task_display_fix.py

- scripts/mail_operations.py

- scripts/manage_mail_stack.py

- scripts/manage_mail_sync.py

- scripts/mark_market_intelligence_candidates.py

- scripts/market_intelligence_to_leads.py

- scripts/migrate_mail_production.py

- scripts/migrate_sales_leads.py

- scripts/monitor_wecom_email_replies.py

- scripts/openclaw_search_intelligence.py

- scripts/patch_attachment_order.py

- scripts/patch_wecom_mail_batch.py

- scripts/patch_wecom_ui.py

- scripts/plan_intelligence_history.py

- scripts/preflight_mail_send_auth.py

- scripts/prepare_crm_intake_blockers.py

- scripts/prepare_mail_acceptance_fix.py

- scripts/prepare_mail_stack.py

- scripts/prepare_openclaw_dual_config.py

- scripts/prepare_production_mail_idle.py

- scripts/probe_wecom_mail_mcp.py

- scripts/prune_mail_research.py

- scripts/reconcile_intelligence_links.py

- scripts/reconcile_screening_against_customer_snapshot.py

- scripts/record_lead_screening_outcome.py

- scripts/repair_intelligence_run_links.py

- scripts/report_lead_screening_performance.py

- scripts/run_apc_source_sync.py

- scripts/run_crm_four_sync.py

- scripts/run_daily_intelligence.py

- scripts/run_fda_503b_lead_linking.py

- scripts/run_fda_503b_lead_linking_local.py

- scripts/source_to_leads.py

- scripts/sync_b_email_drafts_to_wecom.py

- scripts/sync_customers_to_wecom.py

- scripts/test_apc_browser.py

- scripts/test_drugsfda.py

- scripts/test_drugsfda_repository.py

- scripts/test_enforcement_repository.py

- scripts/test_intelligence_service.py

- scripts/test_label_repository.py

- scripts/test_lead_screening_v2.py

- scripts/test_lead_signal_idempotency.py

- scripts/test_local_agent.py

- scripts/test_market_intelligence_code.py

- scripts/test_market_intelligence_scheduler.py

- scripts/test_ndc_repository.py

- scripts/test_orangebook.py

- scripts/test_orangebook_repository.py

- scripts/test_outreach_workbench.py

- scripts/test_shortages_repository.py

- scripts/test_wecom_user_field.py

- scripts/verify_crm_r13_2.py

- stop_dev.py

- tests/test_access_api_postgres.py

- tests/test_attachment_order.mjs

- tests/test_batch_score_leads.py

- tests/test_bridge_transport.py

- tests/test_company_research.py

- tests/test_conversation.mjs

- tests/test_conversation_release.py

- tests/test_crm_batch_resume.py

- tests/test_crm_batch_states.py

- tests/test_crm_four_sync.py

- tests/test_crm_identity_review.py

- tests/test_crm_intake_extraction.py

- tests/test_crm_intake_similar.py

- tests/test_crm_pairing_lifecycle.py

- tests/test_crm_r12_release.py

- tests/test_crm_r13_deploy.py

- tests/test_draft_recovery.py

- tests/test_enable_mail_browserless.py

- tests/test_fda_lead_linking.py

- tests/test_html_browserless_release.py

- tests/test_html_draft_package.py

- tests/test_intelligence_history_registry.py

- tests/test_intelligence_package.py

- tests/test_intelligence_package_cli.py

- tests/test_intelligence_package_postgres.py

- tests/test_intelligence_release.py

- tests/test_intelligence_scoped_sync.py

- tests/test_live_draft_header_diagnostics.py

- tests/test_mail_attachment_workflow.py

- tests/test_mail_auto_save.py

- tests/test_mail_batch.py

- tests/test_mail_batch_api.py

- tests/test_mail_batch_draft_link.py

- tests/test_mail_batch_postgres.py

- tests/test_mail_batch_preview.py

- tests/test_mail_batch_xlsx.py

- tests/test_mail_draft_identity.py

- tests/test_mail_draft_merge.py

- tests/test_mail_future_sync.py

- tests/test_mail_generation_usage.py

- tests/test_mail_idle.py

- tests/test_mail_operations.py

- tests/test_mail_pilot.py

- tests/test_mail_pilot_api.py

- tests/test_mail_pilot_postgres.py

- tests/test_mail_production_migration.py

- tests/test_mail_research.py

- tests/test_mail_research_prune.py

- tests/test_mail_review.mjs

- tests/test_mail_sales_intake.py

- tests/test_mail_send_postgres.py

- tests/test_mail_sending.py

- tests/test_mail_sending_batch.py

- tests/test_mail_sending_release.py

- tests/test_mail_standalone.py

- tests/test_mail_token_receipt.py

- tests/test_mail_usage_package.py

- tests/test_manage_mail_sync.py

- tests/test_openclaw_dual_config.py

- tests/test_prepare_mail_stack.py

- tests/test_production_mail_idle.py

- tests/test_r9_monitor_baseline.py

- tests/test_research_quality.py

- tests/test_resource_permissions.py

- tests/test_sales_lead_mail.py

- tests/test_sales_leads.py

- tests/test_sales_leads_postgres.py

- tests/test_shared_agent_mail_isolation.py

- tests/test_unified_crm_r9_release.py

- tests/test_wecom_mail_batch.mjs

- tests/test_wecom_ui_dispatch.mjs

- tests/test_wecom_ui_patch.py

- utide-crm-tools/bridge-routing.mjs

- utide-crm-tools/conversation.mjs

- utide-crm-tools/mail-review.mjs

- utide-crm-tools/review-renderer.mjs

- utide-crm-tools/src/index.test.ts

- utide-crm-tools/src/index.ts

- utide-crm-tools/turn-guard.mjs

- wecom-bot.mjs



### 精读范围

优先纳入应用运行模块、通道与插件、工作区规则和技能。测试、文档、锁文件及独立运维脚本等保留路径，作为定位资料。路径归类是初筛，实际部署是否加载仍待核实。

### 补充第 1 批（10 个）

#### `modules/wecom_entry/tools/install_rules.py`

61 行。以下是机械定位项，未命中不代表不存在。

- L15 定义 `build_rules`，参数 `existing, fragment`

- L18 条件 `fixture.exists()`

- L20 条件 `existing.count(old) == 1`

- L25 条件 `opening not in existing and closing not in existing`

- L26 条件 `existing.count(opening) != 1 or existing.count(closing) != 1`

- L29 条件 `other in existing`

- L32 条件 `end <= start`

- L35 条件 `section == expected`

- L37 条件 `not reviewed_server and hashlib.sha256(section).hexdigest() not in {V1_RULES_SHA256, V2_WEATHER_RULES_SHA256, V2_SUMMARY_RULES_SHA256, V2_FUZZY_RULES_SHA256, '578a45bbf1d2dfab36d1dd00a563a2e2318828e26021f6304acf9810297b0b96', 'a444e55f054c6df0e2113694487948abd790ba86425f1b9201dc990d794d68f9'}`

- L42 定义 `main`，参数 ``

- L52 条件 `updated == existing`

- L53 条件 `not a.apply`

- L54 条件 `not a.backup_root`

- L61 条件 `__name__ == '__main__'`

- L21 `return existing.replace(old,fragment.rstrip(b'\r\n'),1)`

- L27 `raise ValueError('职责规则标记不完整或重复，未修改。')`

- L29 `if other in existing: raise ValueError('职责规则存在多个版本，未修改。')`

- L32 `if end<=start: raise ValueError('职责规则标记顺序不正确，未修改。')`

- L35 `if section==expected: return existing`

- L38 `raise ValueError('已有职责规则经过定制或版本未知，请人工核对，未修改。')`

- L39 `return existing[:start]+expected+existing[end:]`

- L40 `return existing+b'\n\n'+fragment`

- L52 `if updated==existing: print('同版职责规则已存在，未修改。');return`

- L53 `if not a.apply: print('职责规则可追加或升级；仅检查，未修改：'+str(target));return`

#### `openclaw-handoff/workspace/wecom-crm/AGENTS.md`

- 定义：L1 AGENTS.md - Your Workspace；L3 Utide Sales Scope；L32 First Run；L36 Session Startup；L46 Memory；L55 MEMORY.md - Your Long-Term Memory；L62 Write It Down；L70 Red Lines；L78 Existing Solutions Preflight；L82 External vs Internal；L88 Group Chats；L92 Know When to Speak；L102 React Like a Human；L106 Tools；L118 Heartbeats - Be Proactive；L130 lastChecks；L131 email；L132 calendar；L133 weather；L144 Memory Maintenance；L150 Make It Yours；L154 Related；L160 CRM Write Safety Rule；L164 Read-only operations；L167 确认录入CRM吗？；L183 Write operations；L213 Lead Screening Rule
- 消费与产生：供阅读者或上游载入器读取；文档自身不执行函数或写库。
- 分支：无已识别的可执行条件。
- 顺序约束或前置假设原文：
  - L25：`After submitting background work, query actual batch status once, report only`
  - L57：`- Load **only in the main session** (direct chats with your human). Never load it in shared contexts (Discord, group chats, sessions with other people) - it holds personal context that must not leak to strangers.`
  - L64：`Memory is limited. "Mental notes" don't survive session restarts; files do. Before writing memory files, read them first, then write concrete updates only - never empty placeholders.`
  - L74：`- Before changing config or schedulers (crontab, systemd units, nginx configs, shell rc files), inspect existing state first and preserve/merge by default.`
  - L80：`Before proposing or building a custom system, feature, workflow, tool, integration, or automation, check briefly for open-source projects, maintained libraries, existing OpenClaw plugins, or free platforms that already solve it well enough. Prefer those when adequate. Build custom only when existing options are unsuitable, too expensive, unmaintained, unsafe, non-compliant, or the user explicitly asks for custom. Avoid paid-service recommendations unless the user explicitly approves spend. Keep this lightweight - a preflight gate, not a research assignment.`
  - L90：`You have access to your human's stuff. That doesn't mean you _share_ their stuff. In groups, you're a participant, not their voice or their proxy. Think before you speak.`
  - L162：`CRM read operations and CRM write operations must be treated differently.`
  - L166：`The following operations do NOT require confirmation and must NOT end with`
  - L205：`4. Only after explicit confirmation may the CRM write workflow execute.`
  - L206：`5. CRM records must only be written through the approved CRM API workflow.`

#### `openclaw-handoff/workspace/wecom-crm/SOUL.md`

- 定义：L1 SOUL.md - Who You Are；L7 Core Truths；L19 Boundaries；L26 Vibe；L30 Continuity；L40 Related
- 消费与产生：供阅读者或上游载入器读取；文档自身不执行函数或写库。
- 分支：无已识别的可执行条件。
- 顺序约束或前置假设原文：
  - L13：`**Be resourceful before asking.** Read the file, check the context, search for it. Come back with answers, not questions.`
  - L22：`- When in doubt, ask before acting externally.`

#### `openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/sales-workflow.md`

- 定义：L1 销售与名单邮件专项流程；L5 先读取资料；L18 准备与生成；L32 网页查询的停止规则；L40 XLSX 线索批次邮件；L57 企微来源卡片；L73 card_type；L74 source；L75 main_title；L76 sub_title_text；L77 jump_list；L78 card_action；L88 调查预算与交付；L93 名单调查执行入口
- 消费与产生：供阅读者或上游载入器读取；文档自身不执行函数或写库。
- 分支：无已识别的可执行条件。
- 顺序约束或前置假设原文：
  - L5：`## 先读取资料`
  - L14：`以上文件是当前业务依据。无法读取时明确报告缺失或权限问题，不声称已读取，不依赖旧聊天补齐公司事实；请用户提供必要摘录即可继续准备建议。不得为读文件改用 Shell、读取密钥或数据库直连。产品名称/编号、CAS、纯度、盐型逐项对应，不跨行拼接；Amycretin为≥95.0%，不能泛称全目录≥99.0%。DMF“可提供支持”不等于已登记、获批或可供某市场使用，“未注明”也不等于没有；价格、库存、MOQ、交期、GMP及具体监管适用性均按实际项目确认。公司宣传表类别不是产品获批状态。资料冲突时说明差异并请销售核实，不自行选高规格或更强承诺。`
  - L23：`- 已有可用网页工具时，优先核对客户官网及其官方项目页面，记录页面链接和查询日期。网页工具不可用时使用用户给出的背景，并标记“用户提供，未独立核实”；不可伪造浏览或来源。`
  - L26：`- 业务关联都无法确定时，说明缺少哪条信息，先补资料；不生成冒充个性化的可发送稿。`
  - L28：`- 产品处于“产品/开发项目覆盖”不代表可直接供应；具体分子、现货、规格、报价、交期及文件状态必须有对应依据。客户事实与公司能力均不得凭空补齐。`
  - L37：`- 达到次数上限、工具明确超时，或本轮不再获得新证据时，返回已获得结果与关键缺口。关联证据不足则请用户补一条业务信息，不无限等待；用户推广项仍为占位符时先澄清，不用扩大搜索代替。`
  - L38：`- 这些是模型执行约定，不是程序强制超时或自动重试控制。用户明确要求深入研究时可另行约定范围；不得声称 Skill 已修复网络或搜索服务。`
  - L42：`名单由可信企微通道上传，返回批次编号。上传结果不等于允许生成或保存草稿；不读取任意服务器文件路径，不猜测批次或线索编号。优先原样转达程序接收摘要；未收到处理要求时不额外调用status、不展开正常记录，用户明确开始时才调用生成。`
  - L47：`- 生成统一由当前OpenClaw按上面的单封规则逐封完成，再用`edit`提交正文；有效待处理行无需先调用`generate`。旧`generate`仅用于兼容旧流程，新流程不要再额外调用后端模型。不自动登记或更新CRM。`
  - L48：`- `edit`：提供 `batch_id,item_id,version,subject,body`。待处理行可直接提交本模型生成的单封正文；未保存时只更新建议、使旧审核失效；已保存时先从status取有效version，由后端找当前原稿并复用单封续改，保留可合并的人工修改和HTML，不重新生成替代稿。明确只展示不保存时仅预览。冲突后停止本轮写入，下一轮按用户选择提交完整正文和后端原始revision；邮箱结果不明或关联歧义时不重试。`exclude` 仅排除未保存建议，不删除邮箱草稿。`
  - L53：`批次首期最多100行、8MB，新批次仅依赖本人邮箱权限，不要求CRM销售身份；CRM重复提示只作参考。历史已关联CRM的批次保留原权限校验，不自动解除绑定。没有成功返回不能声称已生成或保存；生成/保存不等同登记CRM。`
  - L55：`缺邮箱的有效行也可生成并保存，收件人标为待补充；已有联系人姓名用于称呼，已有邮箱直接填写，不添加无关待补说明。保存保持串行，每10封一组处理，最终汇总实际成功/失败/待核对数量，不把提交当成功。个别失败不影响其他项；结果不明的项先核对，不重写。缺必要信息通过question_action missing保留原任务，之后补充继续；普通方案选择可用selection并给推荐，发送与CRM确认不得设置超时默认。`
  - L63：`客户未登记不妨碍准备或保存本人普通邮件草稿，不要求先查询/登记CRM。没有实际发送时，不把生成建议或创建草稿登记为已触达。`
  - L65：`1. 邮件主题、正文和必要的待确认项直接展示在聊天中；来源卡片放在邮件建议之后，最多 3 张，每个实际使用的独立页面一张，去重。普通来源链接仍在正文之外保留，作为卡片渲染异常时的核对入口。`
  - L66：`2. 只引用工具实际返回或用户提供的链接。页面全文已获取、仅有搜索摘要、用户提供未独立核实，要明确区分；没有正文时不得标为已阅读全文。纯用户描述无链接、本地公司资料、无法获取且没有可用摘要的页面用普通文字说明，不伪造网页卡片。`
  - L69：`5. 下例仅为字段结构，所有方括号内容必须换成实际资料；链接只使用公开 HTTP/HTTPS 页面，两个 url 使用同一原始来源地址。不得携带授权码、访问令牌、内部链接或个人邮箱内容。示例 example.com 不得作为真实客户来源输出。`
  - L82：``task_id` 等通道标识遵循运行时已有企微卡片规范，优先由通道生成或规范化；不要伪造真实时间戳。卡片只用于浏览来源，不加“确认保存/发送”按钮；邮箱草稿确认继续使用后端完整预览及原确认 token。`
  - L84：`来源卡片、原文链接、研究摘要和代码块都不得写入邮件工具的 `body`。用户只要求改邮件措辞时，复用本轮仍适用的依据，不重复研究或重复发送未变化的卡片。`
  - L90：`相同确认或权限错误停止本批次后续保存，保留正文和已保存结果，不自动取消、不循环重新预览；结果不明先核对。只操作本人绑定且授权的邮箱。`
  - L91：`批量先汇总总数、已保存数、待补收件人数和失败数，再按公司展示主题正文，最后说明成功草稿位于本人邮箱、未发送。仅draft_created计为成功。`

#### `utide-crm-tools/package.json`

- 定义：L2 name；L3 version；L4 type；L5 private；L6 scripts；L7 build；L8 plugin:build；L9 plugin:validate；L10 test；L12 files；L35 peerDependencies；L36 openclaw；L38 dependencies；L39 typebox；L41 devDependencies；L42 openclaw；L43 typescript；L44 vitest；L46 engines；L47 node；L49 openclaw；L50 extensions
- 消费与产生：由对应配置加载器读取并形成配置对象；此 JSON 自身无执行副作用。
- 分支：无已识别的可执行条件。
- 顺序约束或前置假设原文：
  - 未命中明确的顺序或前置条件文字。

#### `utide-crm-tools/tsconfig.json`

- 定义：L2 compilerOptions；L3 target；L4 module；L5 moduleResolution；L6 strict；L7 declaration；L8 outDir；L9 skipLibCheck；L11 include
- 消费与产生：由对应配置加载器读取并形成配置对象；此 JSON 自身无执行副作用。
- 分支：无已识别的可执行条件。
- 顺序约束或前置假设原文：
  - 未命中明确的顺序或前置条件文字。

#### `utide-crm-tools/vitest.config.ts`

- 定义：L4 test；L5 environment；L6 include
- 消费与产生：静态命中的参数、文件、运行和断言调用：未命中本扫描的 I/O 模式。
- 分支：无已识别的可执行条件。
- 顺序约束或前置假设原文：
  - 未命中明确的顺序或前置条件文字。

#### `app/agent/exhibitors.py`

- 定义及输入参数：
  - L20 `def parse_xlsx(content):`
  - L26 `def xml(name):`
  - L79 `def connect():`
  - L92 `def upload(owner, filename, content):`
  - L102 `def latest_batch(owner):`
  - L108 `def latest_run(owner):`
  - L119 `def chat_json(client, system, data, *, on_response=None):`
  - L133 `def screen(client, company):`
  - L156 `def enrich(client, search, company):`
  - L194 `def start(owner, batch_id, limit, deep):`
  - L214 `def work(run, rows, client, search, deep):`
- 消费：
  - L2 `import io`
  - L3 `import json`
  - L4 `import os`
  - L5 `from pathlib import Path`
  - L6 `import re`
  - L7 `import sqlite3`
  - L8 `import uuid`
  - L9 `import zipfile`
  - L10 `import xml.etree.ElementTree as ET`
  - L11 `from concurrent.futures import ThreadPoolExecutor`
  - L12 `from urllib.parse import urlsplit`
- 生产及副作用：
  - L22 `raise ValueError('文件过大，限8MB。')`
  - L25 `raise ValueError('压缩内容超过安全限制。')`
  - L29 `raise ValueError('不支持含外部实体的文件。')`
  - L30 `return ET.fromstring(data)`
  - L50 `if len(all_rows) > 2500: raise ValueError('最多支持2500行。')`
  - L65 `if not result: raise ValueError('找不到公司名称列。请使用 company-name、Company 或 公司名称表头。')`
  - L76 `return list(unique.values()), len(result)`
  - L89 `return conn`
  - L93 `if not filename.lower().endswith('.xlsx'): raise ValueError('目前仅支持xlsx文件。')`
  - L97 `c.execute('INSERT INTO batches (id,owner,name,rows) VALUES (?,?,?,?)',`
  - L99 `return {'batch_id': batch, 'count': len(rows), 'original': original}`
  - L104 `row = c.execute('SELECT * FROM batches WHERE owner=? ORDER BY created DESC,rowid DESC LIMIT 1', (owner,)).fetchone()`
  - L105 `return dict(row) if row else None`
  - L110 `row = c.execute('SELECT * FROM runs WHERE owner=? ORDER BY created DESC,rowid DESC LIMIT 1', (owner,)).fetchone()`
  - L111 `if not row: return None`
  - L116 `return data`
  - L129 `if not isinstance(result, dict): raise ValueError('模型结果不是JSON对象。')`
  - L130 `return result`
  - L143 `Return ONLY JSON: {"tier":"S|A|B|C|Exclude", "score":0,`
  - L148 `if result.get('tier') not in {'S','A','B','C','Exclude'}: raise ValueError('评级无效。')`
  - L151 `raise ValueError('评分无效。')`
  - L152 `if result.get('confidence') not in {'High','Medium','Low'}: raise ValueError('置信度无效。')`
  - L153 `return {**company, **{k: result.get(k, '') for k in ('tier','score','confidence','reason','gaps','archetype')}}`
  - L168 `Return ONLY JSON {"contacts":[{"kind":"email|phone|whatsapp|linkedin",`
  - L172 `"gaps":"missing information"}. Empty contacts is acceptable. Return at most 8 contacts.`
  - L190 `return {'contacts':kept, 'contact_status':'pending_review' if kept else 'not_found',`
  - L198 `if deep and not search.configured: raise ValueError('阿里云搜索未配置，不能深挖联系人。请先设置ALIYUN_SEARCH_API_KEY，或仅执行“初筛参展商”。')`
  - L201 `c.execute('BEGIN IMMEDIATE')`
  - L202 `batch = c.execute('SELECT * FROM batches WHERE id=? AND owner=?', (batch_id,owner)).fetchone()`
  - L203 `if not batch: raise ValueError('名单不存在或不属于你。')`
  - L204 `running = c.execute("SELECT 1 FROM runs WHERE owner=? AND status='running' AND pid=?", (owner,os.getpid())).fetchone()`
  - L205 `if running: raise ValueError('已有名单任务运行中，请先查看进度。')`
  - L208 `c.execute('INSERT INTO runs (id,batch,owner,status,results,pid) VALUES (?,?,?,\'running\',\'[]\',?)',`
  - L210 `POOL.submit(work, run, rows, client, search, deep)`
  - L211 `return run, len(rows)`
  - L229 `c.execute('UPDATE runs SET results=? WHERE id=?', (json.dumps(results,ensure_ascii=False),run))`
  - L231 `c.execute("UPDATE runs SET status='completed' WHERE id=?", (run,))`
  - L234 `c.execute("UPDATE runs SET status='failed',error='任务中断，请检查本地服务' WHERE id=?", (run,))`
- 分支与异常：
  - L21 `if len(content) > MAX_BYTES:`
  - L24 `if sum(i.file_size for i in z.infolist()) > 32 * 1024 * 1024 or len(z.infolist()) > 1000:`
  - L28 `if b'<!DOCTYPE' in data or b'<!ENTITY' in data:`
  - L32 `if 'xl/sharedStrings.xml' in z.namelist():`
  - L36 `if not re.fullmatch(r'xl/worksheets/sheet\d+\.xml', name):`
  - L41 `if cell.find('m:f', NS) is not None:`
  - L45 `if cell.get('t') == 's': value = strings[int(value)]`
  - L46 `elif cell.get('t') == 'inlineStr':`
  - L50 `if len(all_rows) > 2500: raise ValueError('最多支持2500行。')`
  - L57 `candidate = {col: aliases[value.lower()] for col, value in row.items() if value.lower() in aliases}`
  - L58 `if 'company_name' in candidate.values():`
  - L61 `if not mapping: continue`
  - L63 `if data.get('company_name'):`
  - L65 `if not result: raise ValueError('找不到公司名称列。请使用 company-name、Company 或 公司名称表头。')`
  - L70 `if key not in unique:`
  - L72 `else:`
  - L74 `if row.get(field) and row[field] not in unique[key].get(field, ''):`
  - L84 `conn.executescript('''CREATE TABLE IF NOT EXISTS batches`
  - L86 `CREATE TABLE IF NOT EXISTS runs`
  - L93 `if not filename.lower().endswith('.xlsx'): raise ValueError('目前仅支持xlsx文件。')`
  - L105 `return dict(row) if row else None`
  - L111 `if not row: return None`
  - L113 `if data['status'] == 'running' and data['pid'] != os.getpid():`
  - L124 `if on_response is not None:`
  - L127 `if value.startswith('```'): value = re.sub(r'^```(?:json)?\s*|\s*```$', '', value)`
  - L129 `if not isinstance(result, dict): raise ValueError('模型结果不是JSON对象。')`
  - L148 `if result.get('tier') not in {'S','A','B','C','Exclude'}: raise ValueError('评级无效。')`
  - L150 `if isinstance(score, bool) or not isinstance(score, (int,float)) or not 0 <= score <= 100:`
  - L152 `if result.get('confidence') not in {'High','Medium','Low'}: raise ValueError('置信度无效。')`
  - L162 `sources = [s for s in sources if urlsplit(s.get('url','')).scheme == 'https']`
  - L178 `if not isinstance(contact, dict): continue`
  - L181 `if not all(isinstance(v,str) and v.strip() for v in (value,quote,company_quote)): continue`
  - L182 `if quote not in raw or value not in quote or company_quote not in raw: continue`
  - L184 `if kind not in {'email','phone','whatsapp','linkedin'}: continue`
  - L185 `if kind == 'email' and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value): continue`
  - L186 `if kind == 'linkedin' and urlsplit(value).hostname not in ('linkedin.com','www.linkedin.com'): continue`
  - L187 `if kind == 'whatsapp' and not re.search(r'whatsapp|wa\.me', quote, re.I): continue`
  - L188 `if any(contact.get(k) and contact[k] not in raw for k in ('name','role')): continue`
  - L190 `return {'contacts':kept, 'contact_status':'pending_review' if kept else 'not_found',`
  - L198 `if deep and not search.configured: raise ValueError('阿里云搜索未配置，不能深挖联系人。请先设置ALIYUN_SEARCH_API_KEY，或仅执行“初筛参展商”。')`
  - L203 `if not batch: raise ValueError('名单不存在或不属于你。')`
  - L205 `if running: raise ValueError('已有名单任务运行中，请先查看进度。')`
  - L220 `result['contact_status'] = 'not_requested' if not deep else 'not_high_priority'`
  - L221 `if deep and result['tier'] in {'S','A'}:`
  - L223 `except Exception as exc:`
  - L226 `except Exception as exc:`
  - L232 `except Exception:`
- 顺序与前置原文候选：
  - L66 `# Exact names only; do not merge parent companies/departments using fuzzy matching.`

#### `app/agent/outreach.py`

- 定义及输入参数：
  - L9 `def message_id(value):`
  - L13 `def header_kind(message):`
  - L22 `def occurred_at(message):`
  - L30 `def record_headers(conn, mailbox_name, leads, sent_messages, inbox_messages):`
  - L40 `def record(lead_id, message, kind):`
  - L111 `def summary(conn):`
- 消费：
  - L2 `from datetime import datetime, timezone`
  - L3 `from email.utils import getaddresses, parsedate_to_datetime`
  - L4 `import re`
  - L6 `from psycopg.rows import dict_row`
- 生产及副作用：
  - L10 `return (value or '').strip().strip('<>')  # Message-ID local part is case-sensitive.`
  - L16 `return 'failure_notice'  # Headers alone cannot distinguish hard/soft/delayed DSNs.`
  - L18 `return 'auto_reply'`
  - L19 `return 'reply_unreviewed'  # Human/positive/negative requires review, not a guess.`
  - L25 `return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value`
  - L27 `return None`
  - L38 `cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ('utide-outreach-monitor',))`
  - L43 `return`
  - L44 `cur.execute('''INSERT INTO outreach_email_events`
  - L59 `cur.execute('''SELECT message_id, lead_id FROM outreach_email_events`
  - L73 `cur.execute('''SELECT * FROM outreach_email_events WHERE lead_id = %s`
  - L89 `cur.execute('''UPDATE lead_screening_results SET`
  - L108 `return counts`
  - L113 `cur.execute('''WITH accounts AS (`
  - L142 `cur.execute('''SELECT COALESCE(NULLIF(BTRIM(outreach_owner_userid), ''), '未分配') AS salesperson_userid,`
  - L163 `return data`
- 分支与异常：
  - L15 `if content_type == 'multipart/report' and message.get_param('report-type') == 'delivery-status':`
  - L17 `if message.get('Auto-Submitted', 'no').lower() != 'no' or message.get('X-Autoreply') or message.get('X-Autorespond'):`
  - L25 `return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value`
  - L26 `except (TypeError, ValueError, OverflowError):`
  - L42 `if not mid or not when:`
  - L48 `if cur.rowcount:`
  - L57 `if len(matches) == 1:  # Ambiguous shared addresses are not guessed.`
  - L67 `matched = set().union(*(outbound.get(ref, set()) for ref in refs)) if refs else set()`
  - L68 `if len(matched) == 1:`
  - L76 `sent = [e for e in events if e['event_kind'] == 'sent']`
  - L77 `incoming = [e for e in events if e['event_kind'] != 'sent']`
  - L78 `if not sent:`
  - L80 `latest = incoming[-1] if incoming else None`
  - L82 `'reply_unreviewed': 'unreviewed'}.get(latest['event_kind'] if latest else '', 'awaiting')`
  - L87 `if len(sent) > 1 and status == 'awaiting':`
  - L94 `THEN email_delivery_status ELSE 'sent_unconfirmed' END,`
  - L96 `THEN email_reply_status ELSE %s END,`
  - L98 `WHEN email_reply_status IN ('human_reply','positive','negative') THEN next_action ELSE %s END,`
  - L101 `ELSE GREATEST(next_followup_at, %s + INTERVAL '96 hours') END,`
  - L102 `outreach_status = CASE WHEN outreach_status = 'replied' THEN outreach_status ELSE 'contacted' END,`
  - L140 `data['reply_rate'] = round(100 * data['replied'] / denom, 1) if denom else None`
  - L160 `'reply_rate': round(100 * row['replied'] / base, 1) if base else None,`
- 顺序与前置原文候选：
  - L1 `"""Header-only outreach evidence, replay-safe counts and conservative statuses."""`
  - L137 `# so normalize at the boundary before scheduler JSON serialization.`

#### `app/agent/service.py`

- 定义及输入参数：
  - L27 `class PendingAction:`
  - L35 `class AgentRepository:`
  - L36 `def outreach_summary(self):`
  - L41 `def followup_queue(self, queue):`
  - L57 `def review_outreach(self, screening_id, status, principal):`
  - L86 `def get_user(self, wecom_userid: str) -> dict[str, Any] | None:`
  - L101 `def audit(self, wecom_userid: str | None, command_text: str, result_type: str) -> None:`
  - L113 `def dashboard(self) -> dict[str, Any]:`
  - L144 `def priority_leads(self, limit: int = 10) -> list[dict[str, Any]]:`
  - L165 `def draft_targets(self, company_query: str) -> list[dict[str, Any]]:`
  - L198 `def run_project_command(args: list[str], timeout: int = 900) -> dict[str, Any]:`
  - L216 `class LocalAgentService:`
  - L219 `def __init__(`
  - L231 `def handle(self, message, confirmation_token=None, actor_userid=None):`
  - L238 `def _handle(`
  - L452 `def _authorize_action(self, principal, kind):`
  - L467 `def _audit(self, actor_userid: str | None, command: str, result_type: str) -> None:`
  - L471 `def _request_confirmation(self, kind: str, args: dict[str, Any], description: str, actor_userid=None) -> dict[str, Any]:`
  - L488 `def _confirm(self, token: str, actor_userid=None) -> dict[str, Any]:`
  - L544 `def _dashboard(self) -> dict[str, Any]:`
  - L558 `def _priority_leads(self, limit: int) -> dict[str, Any]:`
  - L567 `def _help(prefix: str | None = None) -> dict[str, Any]:`
  - L590 `def _extract_company_for_draft(text: str) -> str:`
- 消费：
  - L1 `from __future__ import annotations`
  - L3 `from dataclasses import dataclass`
  - L4 `from datetime import datetime, timedelta, timezone`
  - L5 `import re`
  - L6 `import secrets`
  - L7 `import subprocess`
  - L8 `import sys`
  - L9 `import threading`
  - L10 `from pathlib import Path`
  - L11 `from typing import Any, Callable`
  - L13 `import requests`
  - L14 `from psycopg.rows import dict_row`
  - L16 `from app.db import get_connection`
  - L17 `from app.access_control import load_principal`
  - L18 `from fastapi import HTTPException`
  - L19 `from app.search.aliyun import AliyunWebSearch, SearchNotConfigured`
  - L245 `principal = load_principal(actor_userid)`
  - L472 `self._authorize_action(load_principal(actor_userid), kind)`
  - L494 `self._authorize_action(load_principal(actor_userid), action.kind)`
  - L512 `changed = self.repository.review_outreach(**action.args, principal=load_principal(actor_userid))`
- 生产及副作用：
  - L39 `return summary(conn)`
  - L50 `cur.execute('''SELECT screening_id, company_name, ai_lead_tier,`
  - L55 `return [dict(row) for row in cur.fetchall()]`
  - L60 `cur.execute('SELECT outreach_owner_userid FROM lead_screening_results WHERE screening_id=%s FOR UPDATE', (screening_id,))`
  - L63 `raise HTTPException(404, '未找到可操作客户')`
  - L66 `cur.execute('''UPDATE lead_screening_results SET do_not_contact = TRUE,`
  - L70 `cur.execute('''UPDATE lead_screening_results SET email_delivery_status = 'bounced',`
  - L74 `cur.execute('''UPDATE lead_screening_results SET email_reply_status = %s,`
  - L83 `conn.commit()`
  - L84 `return changed`
  - L89 `cur.execute(`
  - L99 `return dict(row) if row else None`
  - L104 `cur.execute(`
  - L111 `conn.commit()`
  - L116 `cur.execute(`
  - L142 `return summary`
  - L147 `cur.execute(`
  - L163 `return [dict(row) for row in cur.fetchall()]`
  - L168 `cur.execute(`
  - L195 `return [dict(row) for row in cur.fetchall()]`
  - L209 `return {`
  - L233 `return self._handle(message, confirmation_token, actor_userid)`
  - L236 `return {'type':'forbidden','message':'账号、资源或邮箱权限不足。'}`
  - L247 `return {'type':'identity','message':f'你的企微 userid：{principal.userid}'}`
  - L250 `return {'type':'forbidden','message':'账号、资源或邮箱权限不足。'}`
  - L255 `return result`
  - L265 `return {'type':'result','message':'尚无参展商筛选任务，请先上传xlsx名单。'}`
  - L274 `return {'type':'leads','message':f"任务状态：{run['status']}；已处理{len(run['results'])}条。以下为本批次前10条，联系方式待核验；未录入CRM、未发邮件。",'data':rows}`
  - L277 `return {'type':'result','message':'请在私聊发送参展商xlsx文件，再说“初筛参展商”或“筛选参展商并深挖联系人”。不会改为筛选数据库旧情报。'}`
  - L284 `return {'type':'error','message':'名单已保存，但阿里云搜索未配置，暂不能深挖联系人。请先配置ALIYUN_SEARCH_API_KEY；也可以先说“初筛参展商”。'}`
  - L285 `return self._request_confirmation('exhibitors',`
  - L298 `return {'type': 'leads', 'message': f'找到 {len(rows)} 条待办（最多30条）。', 'data': rows}`
  - L303 `return {'type': 'dashboard', 'data': data, 'message': (`
  - L318 `return result`
  - L322 `return result`
  - L333 `return result`
  - L338 `return result`
  - L344 `return result`
  - L364 `return result`
  - L374 `return result`
  - L387 `return result`
  - L405 `return result`
  - L413 `return result`
  - L425 `return result`
  - L438 `return result`
  - L446 `return result`
  - L450 `return result`
  - L457 `raise ValueError('试验邮箱请通过utide_agent_command的mail_action使用持久化流程。')`
  - L465 `raise HTTPException(403, '未知操作')`
  - L481 `return {`
  - L491 `return {'type': 'forbidden', 'message': '只能由发起操作的用户确认。'}`
  - L496 `return {'type':'forbidden','message':'操作权限已失效。'}`
  - L500 `return {'type':'error','message':'确认已被使用。'}`
  - L502 `return {"type": "error", "message": "确认已失效，请重新发出指令。"}`
  - L508 `return {'type':'result','message':f'已提交{count}家参展商筛选，任务{run[:8]}。请发送“查看参展商进度”或“查看参展商结果”。'}`
  - L510 `return {'type':'error','message':str(exc)}`
  - L513 `return {'type': 'result' if changed else 'error',`
  - L536 `return {"type": "error", "message": "不支持的操作。"}`
  - L538 `return {`
  - L546 `return {`
  - L560 `return {`
  - L587 `return {"type": "help", "message": message, "examples": examples}`
  - L598 `return match.group(1).strip(" ：:，,。.")`
  - L599 `return ""`
- 分支与异常：
  - L62 `if target is None:`
  - L65 `if status == 'blocked':`
  - L69 `elif status == 'bounced':`
  - L73 `else:`
  - L77 `do_not_contact = CASE WHEN %s = 'negative' THEN TRUE ELSE do_not_contact END,`
  - L99 `return dict(row) if row else None`
  - L135 `summary["reply_rate_pct"] = round(100 * replied / contacted, 1) if contacted else 0`
  - L156 `CASE ai_lead_tier WHEN 'S' THEN 1 WHEN 'A' THEN 2 ELSE 3 END,`
  - L188 `CASE WHEN LOWER(result.company_name) = LOWER(%s) THEN 0 ELSE 1 END,`
  - L208 `output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())`
  - L234 `except (HTTPException, ValueError):`
  - L246 `if (message or '').strip().lower() in {'我的userid','我的 userid','userid','user id'}:`
  - L248 `except (HTTPException, ValueError):`
  - L252 `if confirmation_token:`
  - L258 `if '参展商' in text or ('名单' in text and any(w in text for w in ('筛','联系人','联系方式'))):`
  - L262 `if any(w in text for w in ('结果','进度')):`
  - L264 `if not run:`
  - L276 `if not batch:`
  - L281 `limit = min(total, 500, max(1,int(match[1])) if match else (total if '全部' in text else 10))`
  - L283 `if deep and not self.search_client.configured:`
  - L288 `+ ('并深挖S/A级的公开联系人' if deep else '，本轮不联网查联系人')`
  - L293 `) if keyword in text), None)`
  - L294 `if queue:`
  - L299 `if '外联概览' in text:`
  - L311 `if review:`
  - L319 `if not text:`
  - L324 `if any(word in text for word in ("发送邮件", "批量发送", "直接发送")):`
  - L335 `if any(word in text for word in ("帮助", "怎么用", "功能")):`
  - L340 `if any(word in text for word in ("概览", "仪表盘", "回复率", "统计")):`
  - L346 `if text.startswith(("搜索", "查找", "联网搜索")):`
  - L349 `if not query:`
  - L351 `else:`
  - L359 `except SearchNotConfigured as exc:`
  - L361 `except requests.RequestException as exc:`
  - L366 `if "监控" in text and any(word in text for word in ("邮件", "回复", "邮箱")):`
  - L376 `if "草稿" in text:`
  - L379 `if not ids:`
  - L381 `if not company_query:`
  - L391 `if row["company_name"].strip().casefold() == company_query.casefold()`
  - L395 `if not selected:`
  - L406 `if len(unique_companies) > 1:`
  - L416 `else:`
  - L427 `if "筛选" in text:`
  - L429 `top = min(max(int(count_match.group(1)) if count_match else 10, 1), 100)`
  - L430 `priority = "medium" if "中" in text or "medium" in text.lower() else "high"`
  - L440 `if any(word in text for word in ("客户", "线索", "优先级")):`
  - L442 `limit = min(max(int(count_match.group(1)) if count_match else 10, 1), 50)`
  - L454 `if kind in {'drafts','monitor'}:`
  - L456 `if principal.userid in pilot_users():`
  - L458 `authorize_mail(principal.userid, 'write' if kind == 'drafts' else 'read', principal)`
  - L459 `principal.require('ai_crm', 'read' if kind == 'drafts' else 'write')`
  - L460 `elif kind == 'review_outreach':`
  - L462 `elif kind in {'screen','exhibitors'}:`
  - L464 `else:`
  - L468 `if actor_userid:`
  - L490 `if action and action.actor_userid != actor_userid:`
  - L492 `if action:`
  - L495 `except (HTTPException, ValueError):`
  - L499 `if claimed is not action:`
  - L501 `if not action or action.expires_at < datetime.now(timezone.utc):`
  - L504 `if action.kind == 'exhibitors':`
  - L509 `except (ValueError, RuntimeError) as exc:`
  - L511 `if action.kind == 'review_outreach':`
  - L513 `return {'type': 'result' if changed else 'error',`
  - L514 `'message': '已更新，等待下一次企微同步。' if changed else '未找到该线索编号。'}`
  - L515 `if action.kind in {'monitor', 'drafts'}:`
  - L518 `if action.kind == 'drafts':`
  - L521 `elif action.kind == "screen":`
  - L535 `else:`
  - L539 `"type": "result" if result["ok"] else "error",`
  - L540 `"message": "操作完成。" if result["ok"] else "操作失败，请检查输出。",`
  - L541 `"output": "" if action.kind in {"monitor", "drafts"} else result["output"],`
  - L586 `message = (prefix + "\n" if prefix else "") + "你可以这样对我说：\n- " + "\n- ".join(examples)`
  - L597 `if match:`
- 顺序与前置原文候选：
  - L137 `# workbench states for the displayed reply rate after migration 013.`

#### 本批文件里我没把握的地方
本批为机械定位，实际调用关系、隐式分支及部署加载情况需另行核验。

### 补充第 2 批（10 个）

#### `app/collectors/fda_503b.py`

- 定义及输入参数：
  - L11 `def normalize_columns(df):`
  - L34 `def parse_date(value):`
  - L43 `def parse_facility(value):`
  - L69 `def parse_contact(value):`
  - L91 `def clean_fda_503b(df):`
  - L147 `def fetch_fda_503b():`
  - L184 `def make_source_key(facility_name, city, state):`
  - L253 `def save_to_postgres(conn, df):`
- 消费：
  - L1 `import pandas as pd`
  - L2 `import requests`
  - L3 `from io import StringIO`
  - L4 `import re`
  - L5 `from app.db import get_connection`
  - L6 `import hashlib`
  - L181 `import hashlib`
- 生产及副作用：
  - L32 `return df`
  - L36 `return None`
  - L38 `return pd.to_datetime(`
  - L46 `return None, None, None`
  - L60 `return company, city, state`
  - L62 `return value, None, None`
  - L71 `return None, None`
  - L87 `return contact_name, contact_phone`
  - L89 `return value, None`
  - L145 `return pd.DataFrame(records)`
  - L175 `return table`
  - L177 `raise RuntimeError(`
  - L193 `return hashlib.sha256(`
  - L261 `cur.execute("""`
  - L267 `cur.execute(`
  - L272 `conn.commit()`
- 分支与异常：
  - L35 `if pd.isna(value):`
  - L45 `if pd.isna(value):`
  - L55 `if len(parts) == 3:`
  - L59 `if US_STATE_RE.match(state):`
  - L70 `if pd.isna(value):`
  - L83 `if match:`
  - L170 `if (`
  - L274 `if __name__ == "__main__":`
  - L301 `finally:`
- 顺序与前置原文候选：
  - 此扫描未命中。

#### `app/crm/identity_review.py`

- 定义及输入参数：
  - L17 `class IdentityReviewError(ValueError):`
  - L21 `def token_digest(token):return hashlib.sha256(token.encode()).hexdigest()`
  - L24 `def review_payload(row):`
  - L28 `def fingerprint(value):`
  - L32 `def candidate_version(row):`
  - L36 `def candidate_summary(p,row,ref):`
  - L46 `def validate_decisions(company,candidates,decisions):`
  - L59 `def lookup_candidates(cur,payload):`
  - L86 `class IdentityDecision(BaseModel):`
  - L93 `class IdentityReviewAction(BaseModel):`
  - L102 `class IdentityReviewService:`
  - L103 `def __init__(self,connect=get_connection,batches=None):`
  - L111 `def load(cur,p,token):`
  - L124 `def inspect(self,p,batch_id,row_number):`
  - L148 `def propose(self,p,token,decisions):`
  - L167 `def ensure_candidates_unchanged(review,current):`
  - L173 `def reviewed_exclusions(cur,p,payload,token,batch_customer_ids=()):`
- 消费：
  - L2 `import hashlib`
  - L3 `import json`
  - L4 `import secrets`
  - L5 `from uuid import UUID`
  - L6 `from datetime import datetime,timedelta,timezone`
  - L7 `from fastapi import HTTPException`
  - L8 `from psycopg.rows import dict_row`
  - L9 `from psycopg.types.json import Jsonb`
  - L10 `from pydantic import BaseModel,ConfigDict,Field`
  - L11 `from typing import Literal`
  - L12 `from app.db import get_connection`
  - L13 `from app.leads.service import name_key`
  - L14 `from app.leads.store import duplicate_notice`
- 生产及副作用：
  - L21 `def token_digest(token):return hashlib.sha256(token.encode()).hexdigest()`
  - L25 `return {key:row[key] for key in ('source_batch','source_row','payload','candidates','decisions','state')}`
  - L29 `return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str,separators=(',',':')).encode()).hexdigest()`
  - L33 `return fingerprint({**{key:row.get(key) for key in ('kind','id','name','owner','owner_name','country_region')},'emails':sorted(row.get('emails') or [])})`
  - L43 `return result`
  - L49 `raise IdentityReviewError('请逐一处理本行全部候选，不可遗漏或添加其他候选')`
  - L52 `raise IdentityReviewError('请提供核实结论和依据')`
  - L55 `raise IdentityReviewError('同名主体需管理员进一步核实，不能直接排除精确重复')`
  - L56 `return decisions`
  - L61 `if not company:raise IdentityReviewError('主体核实只适用于新增客户资料')`
  - L63 `cur.execute('SET LOCAL pg_trgm.similarity_threshold = 0.3')`
  - L65 `cur.execute("""SELECT kind,id,name,owner,owner_name,country_region,emails,score FROM (`
  - L82 `if len(rows)>20:raise IdentityReviewError('相近候选超过20条，请补充公司资料缩小范围后核实')`
  - L83 `return rows`
  - L114 `if not isinstance(token,str) or not token.startswith('ir.'):raise IdentityReviewError('请使用本次主体核实凭据')`
  - L115 `cur.execute('SELECT *,snapshot_hash AS scope_hash FROM crm_operation_previews WHERE token_hash=%s AND actor_userid=%s FOR UPDATE',(token_digest(token),p.userid))`
  - L117 `if not row:raise HTTPException(404,'未找到本人主体核实记录')`
  - L118 `if row['salesperson_userid']!=p.salesperson_id:raise IdentityReviewError('销售映射已变化，请重新核实')`
  - L119 `if row['expires_at']<=datetime.now(timezone.utc):raise IdentityReviewError('主体核实已过期，请重新查询候选')`
  - L121 `if metadata.get('kind')!='identity_review':raise IdentityReviewError('核实凭据类型不匹配')`
  - L122 `return {**row,**{key:metadata[key] for key in ('source_batch','source_row','payload','candidates','decisions','state')}}`
  - L128 `if batch['state']=='cancelled':raise IdentityReviewError('批次已取消，请重新预览')`
  - L130 `if len(selected)!=1:raise IdentityReviewError('未找到本批次对应行')`
  - L132 `if (item.get('result') or {}).get('status')=='pg_saved':raise IdentityReviewError('本行已经保存，请查看原结果，不重复新建')`
  - L137 `if not candidates:raise IdentityReviewError('当前未找到相近候选，请重新生成录入预览')`
  - L141 `cur.execute("""INSERT INTO crm_operation_previews(token_hash,actor_userid,salesperson_userid,`
  - L144 `return {'review_token':token,'source_row':row_number,'customer':payload.get('customer'),`
  - L151 `if row['state']=='confirmed':raise IdentityReviewError('本次核实已经确认，请使用原核实结果重新预览')`
  - L156 `cur.execute("UPDATE crm_operation_previews SET payload=%s,snapshot_hash=%s WHERE token_hash=%s",`
  - L159 `return {'review_token':token,'scope_hash':scope,'source_row':row['source_row'],`
  - L170 `if before!=after:raise IdentityReviewError('候选资料或负责人已变化，或出现新候选，请重新核实')`
  - L178 `raise IdentityReviewError('本行尚未提出完整的不同主体结论')`
  - L179 `if fingerprint(row['payload'])!=fingerprint(payload):raise IdentityReviewError('录入资料已变化，请重新核实主体')`
  - L183 `return {**{kind:[candidate['id'] for candidate in row['candidates'].values() if candidate['kind']==kind]`
- 分支与异常：
  - L38 `if 'score' in row:result['similarity_score']=row['score']`
  - L40 `except HTTPException:result['can_view_details']=False`
  - L41 `else:`
  - L48 `if len(refs)!=len(set(refs)) or set(refs)!=set(candidates):`
  - L51 `if item['outcome'] not in ('same','different','skip') or not item.get('reason','').strip():`
  - L54 `if item['outcome']=='different' and name_key(candidate['name'])==name_key(company):`
  - L61 `if not company:raise IdentityReviewError('主体核实只适用于新增客户资料')`
  - L82 `if len(rows)>20:raise IdentityReviewError('相近候选超过20条，请补充公司资料缩小范围后核实')`
  - L105 `if batches is None:`
  - L114 `if not isinstance(token,str) or not token.startswith('ir.'):raise IdentityReviewError('请使用本次主体核实凭据')`
  - L117 `if not row:raise HTTPException(404,'未找到本人主体核实记录')`
  - L118 `if row['salesperson_userid']!=p.salesperson_id:raise IdentityReviewError('销售映射已变化，请重新核实')`
  - L119 `if row['expires_at']<=datetime.now(timezone.utc):raise IdentityReviewError('主体核实已过期，请重新查询候选')`
  - L121 `if metadata.get('kind')!='identity_review':raise IdentityReviewError('核实凭据类型不匹配')`
  - L128 `if batch['state']=='cancelled':raise IdentityReviewError('批次已取消，请重新预览')`
  - L129 `selected=[item for item in batch['items'] if item['row']==row_number]`
  - L130 `if len(selected)!=1:raise IdentityReviewError('未找到本批次对应行')`
  - L132 `if (item.get('result') or {}).get('status')=='pg_saved':raise IdentityReviewError('本行已经保存，请查看原结果，不重复新建')`
  - L133 `payload={key:value for key,value in item['preview'].items() if key in ('customer','contact','activity','opportunity','customer_id')}`
  - L137 `if not candidates:raise IdentityReviewError('当前未找到相近候选，请重新生成录入预览')`
  - L151 `if row['state']=='confirmed':raise IdentityReviewError('本次核实已经确认，请使用原核实结果重新预览')`
  - L162 `'items':[{**row['payload'],'identity_review_token':token,'identity_review_version':scope}] if outcomes=={'different'} else [],`
  - L170 `if before!=after:raise IdentityReviewError('候选资料或负责人已变化，或出现新候选，请重新核实')`
  - L177 `if row['state'] not in ('proposed','confirmed') or {item['outcome'] for item in row['decisions']}!={'different'}:`
  - L179 `if fingerprint(row['payload'])!=fingerprint(payload):raise IdentityReviewError('录入资料已变化，请重新核实主体')`
  - L181 `if not (candidate['kind']=='customer' and candidate['id'] in batch_customer_ids)]`
  - L183 `return {**{kind:[candidate['id'] for candidate in row['candidates'].values() if candidate['kind']==kind]`
- 顺序与前置原文候选：
  - L1 `"""Bounded identity review; recording a decision never writes CRM business objects."""`
  - L18 `"""Safe business reason; never include submitted values or database errors."""`
  - L64 `# Existing schemas only; identity evidence is not added to customer field contracts.`

#### `app/crm/intake.py`

- 定义及输入参数：
  - L14 `def execute_intake(data: SalesIntake, principal, request_id, connection_factory):`
- 消费：
  - L5 `from fastapi import HTTPException`
  - L6 `from app import access_control as acl`
  - L7 `from app.crm.models import ActorInput, SalesIntake`
  - L8 `from app.crm.customers import write_customer`
  - L9 `from app.crm.contacts import write_contact`
  - L10 `from app.crm.opportunities import write_opportunity`
  - L11 `from app.crm.activities import write_activity`
- 生产及副作用：
  - L31 `conn.commit()`
  - L33 `return {`
  - L58 `raise`
  - L60 `raise HTTPException(`
- 分支与异常：
  - L44 `} if data.contact else None,`
  - L49 `} if data.opportunity else None,`
  - L57 `except HTTPException:`
  - L59 `except Exception as e:`
- 顺序与前置原文候选：
  - 此扫描未命中。

#### `app/fda_lead_linking.py`

- 定义及输入参数：
  - L7 `class LinkValidationError(ValueError):`
  - L11 `def normalize_company_name(value):`
  - L19 `def link_ids(value):`
  - L29 `def choose_company(name, records, name_field, text_cell):`
  - L40 `def run(conn, *, config, limit=1, facility_id=None, apply=False):`
  - L70 `def read(sheet):`
- 消费：
  - L2 `import re`
  - L3 `import unicodedata`
  - L4 `from psycopg.rows import dict_row`
- 生产及副作用：
  - L16 `return ' '.join(value.split())`
  - L21 `return []`
  - L25 `raise LinkValidationError('Unexpected relation cell format; refusing to overwrite')`
  - L26 `return sorted({item['record_id'] for item in value})`
  - L32 `raise LinkValidationError('Empty company name')`
  - L36 `raise LinkValidationError('Ambiguous company name; manual review required')`
  - L37 `return matches[0] if matches else None`
  - L50 `raise LinkValidationError('limit must be positive')`
  - L53 `raise LinkValidationError('Missing screening mapping: ' + key)`
  - L56 `raise LinkValidationError('Missing FDA mapping: ' + key)`
  - L61 `cur.execute('SELECT pg_try_advisory_lock(503, 503)')`
  - L63 `raise LinkValidationError('Another FDA linking run is active')`
  - L66 `cur.execute('SELECT * FROM fda_503b_facilities WHERE (%s::bigint IS NULL OR id=%s) ORDER BY id LIMIT %s',`
  - L69 `conn.commit()`
  - L71 `return list_smartsheet_records(**config[sheet])`
  - L85 `raise LinkValidationError('Existing FDA link conflicts with name match')`
  - L90 `# Durable intent before add: uncertain POST outcome must never auto-add again.`
  - L92 `cur.execute('SELECT * FROM fda_503b_lead_links WHERE facility_id=%s', (fid,))`
  - L96 `raise LinkValidationError('Saved lead differs from live sheet; manual review required')`
  - L99 `raise LinkValidationError('Prior create outcome uncertain; reconcile live sheet before retry')`
  - L102 `cur.execute('SELECT company_name FROM lead_screening_results WHERE wecom_record_id IS NULL')`
  - L105 `raise LinkValidationError('Matching local lead pending sync; sync it first')`
  - L107 `raise LinkValidationError('Missing FDA source URL')`
  - L118 `cur.execute("INSERT INTO fda_503b_lead_links(facility_id, normalized_name, status) VALUES (%s,%s,'create_started')",`
  - L120 `conn.commit()`
  - L126 `cur.execute("""INSERT INTO fda_503b_lead_links(facility_id, normalized_name, lead_record_id, status)`
  - L130 `conn.commit()`
  - L140 `raise LinkValidationError('FDA relation changed concurrently; manual review required')`
  - L145 `cur.execute("UPDATE fda_503b_lead_links SET status='linked', updated_at=now() WHERE facility_id=%s", (fid,))`
  - L146 `cur.execute('UPDATE fda_503b_facilities SET ai_lead_record_id=%s, entered_ai_screening=TRUE WHERE id=%s', (lead_id, fid))`
  - L147 `conn.commit()`
  - L156 `return report`
  - L160 `cur.execute('SELECT pg_advisory_unlock(503, 503)')`
  - L161 `conn.commit()`
- 分支与异常：
  - L20 `if value is None:`
  - L22 `if not isinstance(value, list) or any(`
  - L31 `if not key or not any(c.isalnum() for c in key):`
  - L33 `matches = [r for r in records if normalize_company_name(`
  - L35 `if len(matches) > 1:`
  - L37 `return matches[0] if matches else None`
  - L49 `if limit is not None and limit < 1:`
  - L52 `if not lm.get(key):`
  - L55 `if not fm.get(key):`
  - L62 `if not cur.fetchone()[0]:`
  - L78 `if not rid or rid not in fda:`
  - L84 `if old and (not lead or old != [lead['record_id']]):`
  - L86 `if not apply:`
  - L87 `report.append({'facility_id': fid, 'action': 'link' if lead else 'create',`
  - L94 `if journal and journal['lead_record_id']:`
  - L95 `if not lead or lead['record_id'] != journal['lead_record_id']:`
  - L97 `if not lead:`
  - L98 `if journal:`
  - L104 `if any(normalize_company_name(r['company_name']) == normalize_company_name(facility['facility_name']) for r in pending):`
  - L106 `if not facility.get('source_url'):`
  - L112 `if not source_field:`
  - L139 `if current_links and current_links != [lead_id]:`
  - L149 `except Exception as exc:`
  - L153 `'reason': str(exc) if isinstance(exc, LinkValidationError) else 'Operation failed; reconcile and retry'})`
  - L154 `if apply:`
  - L157 `finally:`
- 顺序与前置原文候选：
  - L90 `# Durable intent before add: uncertain POST outcome must never auto-add again.`
  - L131 `# Re-read before read/merge/write to retain manual and other facility links.`

#### `app/intelligence/cli_reader.py`

- 定义及输入参数：
  - L14 `class CliReadError(RuntimeError):`
  - L18 `class CliRateLimitError(CliReadError):`
  - L27 `class CliBudgetError(CliRateLimitError):`
  - L32 `def request_budget(limit):`
  - L45 `def reserve_requests(count):`
  - L51 `def _state_path():`
  - L55 `def check_cooldown():`
  - L66 `def _start_cooldown():`
  - L75 `def call(arguments):`
  - L114 `def parse_rows(payload):`
  - L138 `def identifier(value):`
  - L144 `def literal(value):`
  - L151 `def query(doc_id, statement):`
  - L155 `def read_batch(config, record_ids, codes, field_ids):`
  - L180 `def validate_fields(config):`
  - L194 `def find_matches(config, code):`
  - L202 `def read_records(config, *, record_id=None, field_ids=None):`
- 消费：
  - L2 `from __future__ import annotations`
  - L4 `import json`
  - L5 `import os`
  - L6 `import re`
  - L7 `import subprocess`
  - L8 `import time`
  - L9 `import threading`
  - L10 `from contextlib import contextmanager`
  - L11 `from pathlib import Path`
  - L52 `return Path(os.getenv('WECOM_CLI_STATE_FILE', str(Path(__file__).resolve().parents[2] / 'logs' / 'cli-cooldown.json')))`
  - L59 `until = float(json.loads(path.read_text(encoding='utf-8'))['until'])`
  - L67 `seconds = max(60, int(os.getenv('WECOM_CLI_COOLDOWN_SECONDS', '3600')))`
  - L80 `interval = float(os.getenv('WECOM_CLI_MIN_INTERVAL_SECONDS', '2'))`
  - L91 `result = subprocess.run([os.getenv('WECOM_CLI_BIN', 'wecom-cli'), *arguments],`
  - L93 `timeout=int(os.getenv('WECOM_CLI_TIMEOUT_SECONDS', '90')),`
  - L219 `maximum = int(os.getenv('WECOM_CLI_SCAN_MAX_ROWS', '50000'))`
- 生产及副作用：
  - L48 `raise CliBudgetError('Local CLI request budget reached; checkpoint retained')`
  - L52 `return Path(os.getenv('WECOM_CLI_STATE_FILE', str(Path(__file__).resolve().parents[2] / 'logs' / 'cli-cooldown.json')))`
  - L61 `raise CliReadError('Invalid CLI cooldown state; inspect local state file') from None`
  - L63 `raise CliRateLimitError(f'CLI cooldown active; retry after {int(until - time.time()) + 1} seconds')`
  - L71 `temporary.write_text(json.dumps({'until': time.time() + seconds, 'errcode': 850005}), encoding='utf-8')`
  - L82 `raise CliReadError('WECOM_CLI_MIN_INTERVAL_SECONDS must be between 0 and 60')`
  - L96 `raise CliReadError(f'CLI unavailable: {type(exc).__name__}') from None`
  - L100 `raise CliReadError('CLI returned invalid JSON; response not treated as an empty result') from None`
  - L102 `raise CliReadError('CLI returned a non-object response')`
  - L108 `raise CliRateLimitError('CLI rate limited: errcode=850005; batch stopped and cooldown saved')`
  - L110 `raise CliReadError(f'CLI read failed: errcode={safe}')`
  - L111 `return payload`
  - L117 `raise CliReadError(f'CLI query failed: errcode={code if isinstance(code, int) else "unknown"}')`
  - L120 `raise CliReadError('CLI query missing complete single-query values')`
  - L126 `raise CliReadError('CLI row payload is not valid JSON') from None`
  - L128 `raise CliReadError('CLI rows missing or truncated; not an empty result')`
  - L132 `raise CliReadError('CLI query returned an invalid record identity')`
  - L134 `raise CliReadError('CLI query returned duplicate record identities')`
  - L135 `return rows`
  - L140 `raise ValueError('Invalid CLI table/field identifier')`
  - L141 `return '`' + value + '`'`
  - L147 `raise ValueError('Invalid business code or record ID')`
  - L148 `return '"' + value + '"'`
  - L152 `return parse_rows(call(['smartsheet', 'records', 'query', '--docid', doc_id, '--sql', statement]))`
  - L158 `raise CliReadError('CLI batch exceeds 100 rows')`
  - L168 `return []`
  - L173 `raise CliReadError('CLI batch saturated; completeness not confirmed')`
  - L175 `raise CliReadError('CLI batch omitted requested fields')`
  - L176 `return [{'record_id': r['RECORD_ID'], 'values': {`
  - L185 `raise CliReadError('CLI field list missing or incomplete')`
  - L190 `raise CliReadError(f'CRM field name/type mismatch: {config.table}.{column}')`
  - L191 `return True`
  - L199 `return [row['RECORD_ID'] for row in rows]`
  - L209 `raise CliReadError('CLI record identity filter did not match the requested row')`
  - L212 `raise CliReadError('CLI query omitted requested fields')`
  - L215 `return`
  - L233 `raise CliReadError('CLI cursor total is invalid')`
  - L235 `raise CliReadError('CLI cursor total changed during scan; retry when table is stable')`
  - L238 `raise CliReadError('CLI scan total exceeds ceiling; completeness not confirmed')`
  - L243 `raise CliReadError('CLI cursor records missing; completeness not confirmed')`
  - L246 `raise CliReadError('CLI cursor record invalid')`
  - L249 `raise CliReadError('CLI cursor record identity missing')`
  - L251 `raise CliReadError('Duplicate CRM record across cursor pages; completeness not confirmed')`
  - L254 `raise CliReadError('CLI scan ceiling reached; completeness not confirmed')`
  - L257 `raise CliReadError('CLI cursor field values missing')`
  - L265 `raise CliReadError('CLI cursor has_more must be a boolean')`
  - L267 `raise CliReadError('CLI cursor returned conflicting end-of-page metadata')`
  - L270 `raise CliReadError('CLI next cursor missing or did not advance; completeness not confirmed')`
  - L276 `raise CliReadError('CLI cursor total disagrees with received records; completeness not confirmed')`
  - L277 `return`
  - L278 `raise CliReadError('CLI cursor termination metadata missing; completeness not confirmed')`
- 分支与异常：
  - L40 `finally:`
  - L47 `if remaining is not None and remaining < count:`
  - L57 `if path.exists():`
  - L60 `except (ValueError, KeyError, TypeError):`
  - L62 `if until > time.time():`
  - L81 `if not 0 <= interval <= 60:`
  - L84 `if delay > 0:`
  - L87 `if getattr(_budget, 'remaining', None) is not None:`
  - L95 `except (OSError, subprocess.TimeoutExpired) as exc:`
  - L99 `except (ValueError, TypeError):`
  - L101 `if not isinstance(payload, dict):`
  - L104 `code = error.get('code') if isinstance(error, dict) else payload.get('errcode')`
  - L105 `if result.returncode or code != 0:`
  - L106 `if code == 850005:`
  - L109 `safe = code if isinstance(code, int) else 'unknown'`
  - L115 `if payload.get('errcode') != 0:`
  - L117 `raise CliReadError(f'CLI query failed: errcode={code if isinstance(code, int) else "unknown"}')`
  - L119 `if not isinstance(values, list) or len(values) != 1 or payload.get('has_more'):`
  - L122 `if isinstance(value, str):`
  - L125 `except ValueError:`
  - L127 `if not isinstance(value, dict) or not isinstance(value.get('rows'), list) or value.get('has_more'):`
  - L131 `if not isinstance(row, dict) or not isinstance(row.get('RECORD_ID'), str) or not row['RECORD_ID']:`
  - L133 `if len({r['RECORD_ID'] for r in rows}) != len(rows):`
  - L139 `if not isinstance(value, str) or not value or any(c in value for c in ('`', '\n', '\r', '\x00')):`
  - L146 `if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', value):`
  - L157 `if len(record_ids) > 100 or len(codes) > 100:`
  - L159 `columns = [c for c, fid in config.fields.items() if fid in field_ids]`
  - L161 `if record_ids:`
  - L163 `if codes:`
  - L167 `if not conditions:`
  - L172 `if len(rows) >= 1000:`
  - L174 `if any(config.titles[c] not in r for r in rows for c in columns):`
  - L184 `if not isinstance(fields, list) or data.get('has_more') or data.get('total', len(fields)) != len(fields):`
  - L186 `by_id = {f.get('field_id'): f for f in fields if isinstance(f, dict)}`
  - L189 `if field is None or field.get('field_title') != config.titles[column] or field.get('field_type') != config.types[column]:`
  - L203 `columns = [c for c, field in config.fields.items() if field_ids is None or field in field_ids]`
  - L204 `if record_id:`
  - L208 `if len(rows) > 1 or any(row['RECORD_ID'] != record_id for row in rows):`
  - L211 `if any(config.titles[c] not in row for c in columns):`
  - L224 `while True:`
  - L227 `if cursor is not None:`
  - L231 `if reported_total is not None:`
  - L232 `if type(reported_total) is not int or reported_total < 0:`
  - L234 `if expected_total is not None and expected_total != reported_total:`
  - L237 `if expected_total > maximum:`
  - L240 `if records is None and data.get('total') == 0 and not data.get('has_more') and not data.get('next_cursor'):`
  - L242 `if not isinstance(records, list):`
  - L245 `if not isinstance(record, dict):`
  - L248 `if not isinstance(identity, str) or not identity:`
  - L250 `if identity in seen_ids:`
  - L253 `if len(seen_ids) > maximum:`
  - L256 `if not isinstance(values, dict):`
  - L264 `if more is not None and not isinstance(more, bool):`
  - L266 `if more is False and next_cursor:`
  - L268 `if more is True or next_cursor:`
  - L269 `if not isinstance(next_cursor, str) or not next_cursor or not records or next_cursor in seen_cursors:`
  - L274 `if more is False or 'next_cursor' in data or data.get('total') == len(seen_ids):`
  - L275 `if expected_total is not None and expected_total != len(seen_ids):`
- 顺序与前置原文候选：
  - L1 `"""Read-only WeCom CLI adapter. Remote context strings are never executed or forwarded."""`
  - L15 `"""Only safe numeric error codes / local diagnostics, never raw CLI output."""`
  - L218 `# For full scans use the documented opaque cursor, never lexical comparisons.`
  - L259 `# Field identity/name/type was validated separately before synchronization.`

#### `app/intelligence/collectors/clinical_trials.py`

- 定义及输入参数：
  - L7 `def search_studies(`
  - L28 `def extract_company_signals(`
  - L199 `def calculate_clinical_trial_score(`
  - L232 `def get_priority_level(`
  - L247 `def normalize_text(value: str) -> str:`
  - L256 `def product_is_intervention(`
- 消费：
  - L1 `import requests`
- 生产及副作用：
  - L25 `return response.json()`
  - L197 `return signals`
  - L230 `return min(score, 100)`
  - L237 `return "high"`
  - L240 `return "medium"`
  - L243 `return "low"`
  - L245 `return "background"`
  - L248 `return (`
  - L277 `return True`
  - L279 `return False`
- 分支与异常：
  - L71 `if name:`
  - L92 `if location.get("country") == "United States"`
  - L116 `if not sponsor_name:`
  - L144 `if nct_id`
  - L145 `else None`
  - L205 `if (`
  - L211 `if signal.get(`
  - L216 `if signal.get(`
  - L221 `if signal.get(`
  - L236 `if score >= 80:`
  - L239 `if score >= 60:`
  - L242 `if score >= 30:`
  - L276 `if target in normalized_name:`
- 顺序与前置原文候选：
  - 此扫描未命中。

#### `app/intelligence/collectors/openfda/client.py`

- 定义及输入参数：
  - L10 `class OpenFDAError(RuntimeError):`
  - L14 `def request_openfda(`
- 消费：
  - L1 `import os`
  - L2 `from typing import Any, Dict, Optional`
  - L4 `import requests`
  - L39 `api_key = os.getenv("OPENFDA_API_KEY")`
- 生产及副作用：
  - L54 `raise OpenFDAError(`
  - L60 `return {`
  - L66 `raise OpenFDAError(`
  - L71 `return response.json()`
  - L74 `raise OpenFDAError(`
- 分支与异常：
  - L33 `if search:`
  - L36 `if skip:`
  - L41 `if api_key:`
  - L53 `except requests.RequestException as exc:`
  - L59 `if response.status_code == 404:`
  - L65 `if not response.ok:`
  - L73 `except ValueError as exc:`
- 顺序与前置原文候选：
  - L58 `# openFDA commonly returns 404 for no matching records.`

本批文件里我没把握的地方：静态索引无法判定实际部署配置及运行时分支覆盖；关键字可能命中字符串或注释。

#### `app/intelligence/collectors/openfda/drugsfda.py`

- 定义及输入参数：
  - L9 `def search_drugsfda(`
  - L28 `def extract_drugsfda_signals(`
- 消费：
  - L1 `from app.intelligence.collectors.openfda.client import (`
- 生产及副作用：
  - L21 `return request_openfda(`
  - L166 `return signals`
- 分支与异常：
  - L51 `if not sponsor_name:`
  - L64 `if brand_name:`
  - L73 `if dosage_form:`
  - L86 `if ingredient_name:`
  - L93 `if application_number:`
  - L98 `if brand_names:`
  - L106 `if active_ingredients:`
  - L116 `if dosage_forms:`
- 顺序与前置原文候选：
  - 此扫描未命中。

#### `app/intelligence/collectors/openfda/enforcement.py`

- 定义及输入参数：
  - L9 `def search_enforcement(`
  - L29 `def extract_enforcement_signals(`
- 消费：
  - L1 `from app.intelligence.collectors.openfda.client import (`
- 生产及副作用：
  - L22 `return request_openfda(`
  - L159 `return signals`
- 分支与异常：
  - L44 `if not recall_number:`
  - L56 `if dedupe_key in seen:`
  - L87 `if classification:`
  - L92 `if status:`
  - L97 `if recall_date:`
  - L102 `if reason:`
  - L107 `if description:`
  - L112 `if distribution:`
- 顺序与前置原文候选：
  - 此扫描未命中。

#### `app/intelligence/collectors/openfda/label.py`

- 定义及输入参数：
  - L9 `def search_labels(`
  - L28 `def _first(value):`
  - L38 `def _join_values(value):`
  - L52 `def extract_label_signals(`
- 消费：
  - L1 `from app.intelligence.collectors.openfda.client import (`
- 生产及副作用：
  - L21 `return request_openfda(`
  - L30 `return None`
  - L33 `return value[0] if value else None`
  - L35 `return value`
  - L40 `return None`
  - L43 `return ", ".join(`
  - L49 `return str(value)`
  - L211 `return signals`
- 分支与异常：
  - L29 `if not value:`
  - L32 `if isinstance(value, list):`
  - L33 `return value[0] if value else None`
  - L39 `if not value:`
  - L42 `if isinstance(value, list):`
  - L46 `if item`
  - L72 `if not manufacturer_name:`
  - L107 `if not source_record_id:`
  - L115 `if dedupe_key in seen:`
  - L138 `if generic_name:`
  - L143 `if brand_name:`
  - L148 `if substance_name:`
  - L153 `if route:`
  - L158 `if product_ndc:`
  - L163 `if indications:`
- 顺序与前置原文候选：
  - 此扫描未命中。

#### 本批文件里我没把握的地方
本批为机械定位，实际调用关系、隐式分支及部署加载情况需另行核验。

### 补充第 3 批（10 个）

#### `app/intelligence/collectors/openfda/ndc.py`

- 定义及输入参数：
  - L9 `def search_ndc(`
  - L25 `def classify_ndc_signal(`
  - L73 `def extract_ndc_signals(`
- 消费：
  - L1 `from app.intelligence.collectors.openfda.client import (`
- 生产及副作用：
  - L19 `return request_openfda(`
  - L41 `return (`
  - L47 `return (`
  - L53 `return (`
  - L63 `return (`
  - L68 `return (`
  - L219 `return signals`
- 分支与异常：
  - L37 `if (`
  - L46 `if "BULK INGREDIENT" in category:`
  - L52 `if "FURTHER PROCESSING" in category:`
  - L58 `if (`
  - L92 `if not labeler_name:`
  - L118 `if marketing_category`
  - L119 `else product_ndc`
  - L128 `if generic_name:`
  - L133 `if brand_name:`
  - L138 `if dosage_form:`
  - L143 `if route:`
  - L149 `if marketing_category:`
  - L155 `if product_type:`
  - L172 `if dedupe_key in seen:`
- 顺序与前置原文候选：
  - 此扫描未命中。

#### `app/intelligence/collectors/openfda/orangebook.py`

- 定义及输入参数：
  - L9 `def search_orangebook_by_application(`
  - L41 `def _get_primary_product(record):`
  - L53 `def extract_orangebook_signals(`
- 消费：
  - L1 `from app.intelligence.collectors.openfda.client import (`
- 生产及副作用：
  - L34 `return request_openfda(`
  - L48 `return {}`
  - L50 `return products[0]`
  - L538 `return signals`
- 分支与异常：
  - L47 `if not products:`
  - L68 `if not product:`
  - L143 `if name and strength:`
  - L148 `elif name:`
  - L169 `if product_key not in seen:`
  - L174 `if application_number:`
  - L181 `if brand_name:`
  - L186 `if active_ingredients:`
  - L194 `if dosage_form:`
  - L200 `if route:`
  - L205 `if approval_date:`
  - L211 `if marketing_status:`
  - L217 `if (`
  - L226 `if (`
  - L294 `if not patent_number:`
  - L342 `if patent_key in seen:`
  - L361 `if expiration_date:`
  - L367 `if use_code:`
  - L373 `if submission_date:`
  - L379 `if drug_substance_flag:`
  - L384 `if drug_product_flag:`
  - L452 `if not code:`
  - L468 `if exclusivity_key in seen:`
  - L487 `if expiration_date:`
- 顺序与前置原文候选：
  - 此扫描未命中。

#### `app/intelligence/collectors/openfda/shortages.py`

- 定义及输入参数：
  - L9 `def search_shortages(`
  - L28 `def extract_shortage_signals(`
- 消费：
  - L1 `from app.intelligence.collectors.openfda.client import (`
- 生产及副作用：
  - L21 `return request_openfda(`
  - L188 `return signals`
- 分支与异常：
  - L98 `if dedupe_key in seen:`
  - L105 `if generic_name:`
  - L110 `if status:`
  - L115 `if availability:`
  - L120 `if shortage_reason:`
  - L125 `if dosage_form:`
  - L130 `if presentation:`
  - L135 `if initial_posting_date:`
  - L140 `if update_date:`
- 顺序与前置原文候选：
  - 此扫描未命中。

#### `app/intelligence/crm_sync.py`

- 定义及输入参数：
  - L25 `class RowSyncError(ValueError):`
  - L27 `def __init__(self, row_id, message):`
  - L33 `class Config:`
  - L44 `def load_configs():`
  - L96 `def build_values(record, fields, types, *, clear_empty=False):`
  - L126 `def verify_cleared(config, record_id, values):`
  - L142 `def choose_record(matches, *, attempted):`
  - L153 `def lookup_matches(config, code):`
  - L164 `def remote_records(config, *, record_id=None, field_ids=None):`
  - L171 `def _version(table, row):`
  - L175 `def sync_linked_batch(conn, config, row_ids):`
  - L282 `def sync_row(conn, config, row_id):`
  - L344 `def sync_once(conn, configs=None):`
- 消费：
  - L2 `from __future__ import annotations`
  - L4 `import json`
  - L5 `import logging`
  - L6 `import os`
  - L7 `import time`
  - L8 `from dataclasses import dataclass, field`
  - L9 `from datetime import datetime`
  - L10 `from pathlib import Path`
  - L12 `from psycopg.rows import dict_row`
  - L14 `from app.mappings.lead_signals import LEAD_SIGNAL_FIELD_MAP, LEAD_SIGNAL_FIELD_TYPES`
  - L15 `from app.mappings.intelligence_runs import INTELLIGENCE_RUN_FIELD_MAP, INTELLIGENCE_RUN_FIELD_TYPES`
  - L16 `from app.wecom_client import (`
  - L45 `provider = os.getenv('WECOM_READ_PROVIDER', 'openapi')`
  - L49 `path = os.getenv('WECOM_FIELD_MAP_FILE')`
  - L51 `overrides = json.loads(Path(path).read_text(encoding='utf-8-sig'))`
  - L65 `fields[code] = os.getenv('WECOM_INTELLIGENCE_RUNS_CODE_FIELD_ID')`
  - L81 `lookup = dict(corp_id=os.getenv('WECOM_CORP_ID'),`
  - L82 `corp_secret=os.getenv('WECOM_SMARTSHEET_CORP_SECRET'),`
  - L83 `doc_id=os.getenv(prefix + '_DOC_ID'),`
  - L84 `sheet_id=os.getenv(prefix + '_SHEET_ID'))`
  - L85 `webhook = os.getenv(prefix + '_WEBHOOK_URL')`
  - L89 `sheet_title = os.getenv(prefix + '_SHEET_TITLE', '市场情报' if table == 'lead_signals' else '市场情报运行记录')`
  - L236 `write_interval = float(os.getenv('CRM_WRITE_INTERVAL_SECONDS', '2'))`
  - L367 `(min(100, max(1, int(os.getenv('CRM_SYNC_BATCH_SIZE', '100')))),))`
- 生产及副作用：
  - L47 `raise ValueError('WECOM_READ_PROVIDER must be cli or openapi')`
  - L53 `raise ValueError('Field mapping supports only the two intelligence tables')`
  - L72 `raise ValueError(f'Unsupported mapped column: {table}.{key}')`
  - L76 `raise ValueError(f'Missing CRM field IDs for {table}')`
  - L78 `raise ValueError(f'Duplicate CRM field IDs for {table}')`
  - L80 `raise ValueError(f'{table} business code must map to a text field')`
  - L88 `raise ValueError(f'Missing CRM credentials/document configuration for {table}')`
  - L91 `raise ValueError(f'CLI mappings require title for every field: {table}')`
  - L93 `return configs`
  - L115 `raise ValueError(f'Invalid source URL: {column}')`
  - L119 `raise ValueError(f'Timestamp must include timezone: {column}')`
  - L122 `raise ValueError(f'Unsupported CRM field type: {kind}')`
  - L123 `return values`
  - L129 `return`
  - L133 `raise RuntimeError('Cannot verify field clear: remote record missing')`
  - L139 `raise RuntimeError('CRM field clear not yet visible; synchronization not confirmed')`
  - L145 `raise RuntimeError('Duplicate CRM business code; creation blocked')`
  - L147 `return matches[0]`
  - L149 `raise RuntimeError('Creation outcome unknown; reconcile before retry-create')`
  - L150 `return None`
  - L156 `return find_matches(config, code)`
  - L160 `return [r['record_id'] for r in records`
  - L167 `return read_records(config, record_id=record_id, field_ids=field_ids)`
  - L168 `return list_smartsheet_records(**config.lookup)`
  - L172 `return row['updated_at'] if table == 'lead_signals' else (row['run_finished_at'], row['run_status'])`
  - L179 `raise ValueError('Linked batch requires CLI, supported table and at most 100 rows')`
  - L182 `return result`
  - L185 `cur.execute(f'SELECT * FROM {table} WHERE id = ANY(%s) ORDER BY id FOR UPDATE', (row_ids,))`
  - L189 `raise RowSyncError(min(missing), 'Batch source row missing')`
  - L192 `raise RowSyncError(row['id'], 'Linked batch cannot create remote rows')`
  - L194 `raise ValueError('Batch contains nonterminal run')`
  - L200 `raise RowSyncError(row['id'], 'Duplicate batch links or business codes')`
  - L203 `cur.execute(f'SELECT wecom_record_id FROM {table} WHERE wecom_record_id = ANY(%s) '`
  - L208 `raise RowSyncError(row['id'], 'Existing remote link has multiple local owners')`
  - L214 `raise RowSyncError(row['id'], str(exc)) from None`
  - L222 `raise RuntimeError('Created target not yet visible; retain link and retry later')`
  - L223 `raise RowSyncError(row['id'], 'Linked target missing; automatic creation blocked')`
  - L226 `raise RowSyncError(row['id'], 'Linked target code conflicts')`
  - L230 `raise RowSyncError(row['id'], 'Business code belongs to another remote row')`
  - L232 `cur.execute(f"UPDATE {table} SET sync_status = 'pending', sync_last_attempt_at = clock_timestamp() WHERE id = %s",`
  - L235 `conn.commit()`
  - L238 `raise ValueError('CRM_WRITE_INTERVAL_SECONDS must be between 0 and 60')`
  - L244 `cur.execute(f'SELECT * FROM {table} WHERE id = %s FOR UPDATE', (row['id'],))`
  - L248 `raise ValueError('Source row changed before batch update; retry from fresh data')`
  - L250 `conn.commit()`
  - L258 `raise RuntimeError('Batch identity/code readback not confirmed; rows remain pending')`
  - L266 `raise RuntimeError('Batch field clear not confirmed; rows remain pending')`
  - L269 `cur.execute(f'SELECT * FROM {table} WHERE id = %s FOR UPDATE', (row['id'],))`
  - L275 `cur.execute(f"UPDATE {table} SET sync_status = 'synced', last_synced_at = clock_timestamp(), "`
  - L278 `conn.commit()`
  - L279 `return result`
  - L285 `raise ValueError('Unsupported sync table')`
  - L287 `cur.execute(f'SELECT * FROM {table} WHERE id = %s FOR UPDATE', (row_id,))`
  - L290 `conn.commit()`
  - L291 `return 'skipped'`
  - L294 `raise ValueError('Missing database business code; run migration')`
  - L302 `raise RuntimeError('Linked CRM record missing; automatic recreation blocked')`
  - L305 `raise RuntimeError('Linked CRM record business code mismatch; update blocked')`
  - L315 `raise RuntimeError('CRM update identity/code readback not confirmed')`
  - L319 `# Intent must survive a crash, timeout or a successful remote create with failed local commit.`
  - L320 `cur.execute(f"UPDATE {table} SET sync_create_attempted_at = clock_timestamp(), "`
  - L322 `conn.commit()`
  - L325 `raise RuntimeError('Webhook/CLI record identity not yet confirmed; creation intent retained')`
  - L326 `# The collector could change this row after the intent commit.`
  - L327 `cur.execute(f'SELECT * FROM {table} WHERE id = %s FOR UPDATE', (row_id,))`
  - L330 `raise RuntimeError('Source record disappeared during CRM creation')`
  - L332 `cur.execute(f"UPDATE {table} SET wecom_record_id = %s, sync_status = 'pending', "`
  - L335 `conn.commit()`
  - L336 `return 'pending'`
  - L337 `cur.execute(f"UPDATE {table} SET wecom_record_id = %s, sync_status = 'synced', "`
  - L340 `conn.commit()`
  - L341 `return 'synced'`
  - L351 `cur.execute("SELECT pg_try_advisory_lock(hashtext('utide-intelligence:sync')::bigint)")`
  - L353 `conn.commit()`
  - L355 `return result | {'busy': True}`
  - L360 `raise ValueError('Unsupported sync table')`
  - L364 `cur.execute(f"SELECT id FROM {table} WHERE (wecom_record_id IS NULL "`
  - L369 `conn.commit()`
  - L372 `cur.execute(f"SELECT id, sync_error FROM {table} WHERE id = ANY(%s) "`
  - L376 `conn.commit()`
  - L384 `cur.execute(f'UPDATE {table} SET sync_last_attempt_at = clock_timestamp() WHERE id = ANY(%s)',`
  - L386 `conn.commit()`
  - L393 `raise`
  - L397 `raise`
  - L401 `cur.execute(f"UPDATE {table} SET sync_status = 'failed', sync_error = %s WHERE id = ANY(%s)",`
  - L403 `conn.commit()`
  - L410 `cur.execute(f'UPDATE {table} SET sync_last_attempt_at = clock_timestamp() WHERE id = %s', (row_id,))`
  - L411 `conn.commit()`
  - L417 `raise`
  - L420 `raise`
  - L425 `cur.execute(f"UPDATE {table} SET sync_status = CASE "`
  - L429 `conn.commit()`
  - L432 `return result`
  - L436 `cur.execute("SELECT pg_advisory_unlock(hashtext('utide-intelligence:sync')::bigint)")`
  - L437 `conn.commit()`
- 分支与异常：
  - L46 `if provider not in ('openapi', 'cli'):`
  - L50 `if path:`
  - L52 `if set(overrides) - set(TABLES):`
  - L60 `fields = {key: value for key, value in source_map.items() if key not in HUMAN_FIELDS}`
  - L64 `if table == 'intelligence_runs':`
  - L67 `if table in overrides:`
  - L71 `if key not in set(source_map) | {code} or key in HUMAN_FIELDS:`
  - L75 `if not fields.get(code) or any(not isinstance(v, str) or not v.strip() or v.startswith('REQUIRED_') for v in fields.values()):`
  - L77 `if len(set(fields.values())) != len(fields):`
  - L79 `if types.get(code) != 'text':`
  - L86 `required = lookup.values() if provider == 'openapi' else (lookup['doc_id'], lookup['sheet_id'])`
  - L87 `if not webhook or not webhook.startswith('https://') or not all(required):`
  - L89 `sheet_title = os.getenv(prefix + '_SHEET_TITLE', '市场情报' if table == 'lead_signals' else '市场情报运行记录')`
  - L90 `if provider == 'cli' and (set(titles) != set(fields) or not all(titles.values())):`
  - L100 `if value is None or value == '':`
  - L101 `if clear_empty and column in record:`
  - L102 `values[field] = [] if types[column] in ('text', 'single_select', 'url') else None`
  - L105 `if kind == 'text':`
  - L107 `elif kind == 'single_select':`
  - L109 `elif kind == 'number':`
  - L111 `elif kind == 'checkbox':`
  - L112 `values[field] = value if isinstance(value, bool) else str(value).lower() in ('true', '1', 'yes')`
  - L113 `elif kind == 'url':`
  - L114 `if not str(value).startswith(('https://', 'http://')):`
  - L117 `elif kind == 'date_time':`
  - L118 `if not isinstance(value, datetime) or value.tzinfo is None:`
  - L121 `else:`
  - L127 `cleared = {field for field, value in values.items() if value is None or value == []}`
  - L128 `if not cleared:`
  - L131 `if row['record_id'] == record_id), None)`
  - L132 `if remote is None:`
  - L136 `if config.provider == 'cli' and value is False and next((config.types[c] for c, f in config.fields.items() if f == field), None) == 'checkbox':`
  - L138 `if value not in (None, '', []):`
  - L144 `if len(matches) > 1:`
  - L146 `if matches:`
  - L148 `if attempted:`
  - L154 `if config.provider == 'cli':`
  - L157 `# ponytail: full-sheet scan per unlinked row; use a verified filtered API if volume requires it.`
  - L161 `if _plain_text_cell_value(r['values'].get(field)) == code]`
  - L165 `if config.provider == 'cli':`
  - L172 `return row['updated_at'] if table == 'lead_signals' else (row['run_finished_at'], row['run_status'])`
  - L178 `if config.provider != 'cli' or config.table not in TABLES or len(row_ids) > 100:`
  - L181 `if not row_ids:`
  - L188 `if missing:`
  - L191 `if not row['wecom_record_id'] or not row[code_column]:`
  - L193 `if table == 'intelligence_runs' and any(r['run_status'] not in ('success', 'failed') for r in rows):`
  - L199 `if row['wecom_record_id'] in seen_ids or row[code_column] in seen_codes:`
  - L207 `if row['wecom_record_id'] in duplicate_links:`
  - L213 `except ValueError as exc:`
  - L216 `fid for values in payloads.values() for fid, value in values.items() if value is None or value == []}`
  - L219 `target = [r for r in before if r['record_id'] == row['wecom_record_id']]`
  - L220 `if len(target) != 1:`
  - L221 `if row.get('sync_create_attempted_at'):`
  - L225 `if value not in ('', row[code_column]):`
  - L227 `matches = [r['record_id'] for r in before if`
  - L229 `if matches not in ([], [row['wecom_record_id']]):`
  - L237 `if not 0 <= write_interval <= 60:`
  - L240 `if position and write_interval:`
  - L246 `if (current is None or current['wecom_record_id'] != row['wecom_record_id']`
  - L254 `target = [r for r in after if r['record_id'] == row['wecom_record_id']]`
  - L255 `matches = [r['record_id'] for r in after if`
  - L257 `if len(target) != 1 or matches != [row['wecom_record_id']]:`
  - L260 `if value is None or value == []:`
  - L263 `if actual is False and checkbox:`
  - L265 `if actual not in (None, '', []):`
  - L271 `if (current is None or current['wecom_record_id'] != row['wecom_record_id']`
  - L284 `if table not in TABLES:`
  - L289 `if not row or (table == 'intelligence_runs' and row['run_status'] not in ('success', 'failed')):`
  - L293 `if not code:`
  - L298 `if config.provider == 'cli' and record_id:`
  - L301 `if len(remote) != 1:`
  - L304 `if remote_code not in (None, '', code):`
  - L306 `if not record_id:`
  - L309 `if record_id:`
  - L314 `if config.provider == 'cli' and lookup_matches(config, code) != [record_id]:`
  - L316 `else:`
  - L324 `if config.provider == 'cli' and lookup_matches(config, code) != [record_id]:`
  - L329 `if current is None:`
  - L331 `if _version(table, current) != version:`
  - L346 `configs = load_configs() if configs is None else configs`
  - L347 `if any(c.provider == 'cli' for c in configs):`
  - L354 `if not locked:`
  - L359 `if table not in TABLES:`
  - L361 `terminal = "AND run_status IN ('success', 'failed')" if table == 'intelligence_runs' else ''`
  - L362 `changed = 'OR updated_at > last_synced_at' if table == 'lead_signals' else 'OR run_finished_at > last_synced_at'`
  - L370 `if config.provider == 'cli' and ids:`
  - L377 `isolated = [r[0] for r in linked_rows if (r[1] or '').startswith('batch-isolate:')`
  - L379 `normal = [rid for rid in linked if rid not in set(isolated)]`
  - L391 `except CliRateLimitError:`
  - L394 `except CliReadError:`
  - L398 `except Exception as exc:`
  - L406 `ids = [rid for rid in ids if rid not in set(linked)]`
  - L414 `except CliRateLimitError:`
  - L418 `except CliReadError:`
  - L421 `except Exception as exc:`
  - L427 `"THEN 'outcome_unknown' ELSE 'failed' END, sync_error = %s WHERE id = %s",`
  - L433 `finally:`
- 顺序与前置原文候选：
  - L1 `"""CRM synchronization for the two market-intelligence tables only."""`
  - L157 `# ponytail: full-sheet scan per unlinked row; use a verified filtered API if volume requires it.`
  - L234 `# Persist pending status before network writes; any ambiguous result stays retryable.`
  - L252 `# Verify every row before marking any member of this batch synced.`
  - L319 `# Intent must survive a crash, timeout or a successful remote create with failed local commit.`
  - L326 `# The collector could change this row after the intent commit.`
  - L416 `# Stop both tables immediately; never continue spending quota on the next row.`
  - L423 `# Request exception text can contain webhook URLs or tokens. Store only its type.`

#### `app/intelligence/history.py`

- 定义及输入参数：
  - L12 `def registry_path():`
  - L17 `def identity(row):`
  - L21 `def make_registry(report, config, source_sha256):`
  - L42 `def load_registry(config):`
  - L69 `def is_registered(registry, row):`
  - L78 `def guard_new_run(config, row):`
- 消费：
  - L2 `import json`
  - L3 `import os`
  - L4 `from datetime import datetime`
  - L5 `from pathlib import Path`
  - L6 `from zoneinfo import ZoneInfo`
  - L13 `return Path(os.getenv('INTELLIGENCE_HISTORY_FILE', str(`
  - L50 `data = json.loads(registry_path().read_text(encoding='utf-8'))`
- 生产及副作用：
  - L13 `return Path(os.getenv('INTELLIGENCE_HISTORY_FILE', str(`
  - L18 `return tuple(str(row.get(k) or '').strip() for k in KEYS)`
  - L23 `raise ValueError('Only historical run records may be deferred')`
  - L26 `raise ValueError('Audit count mismatch')`
  - L33 `raise ValueError('Audit contains an unsupported historical row; no registry written')`
  - L38 `return dict(version=1, doc_id=config.lookup['doc_id'], sheet_id=config.lookup['sheet_id'],`
  - L44 `return {}`
  - L48 `raise ValueError('Active history registry disappeared; automatic creation blocked')`
  - L49 `return {}`
  - L53 `raise ValueError('History registry document/sheet mismatch')`
  - L58 `raise ValueError('Invalid or repeated history registry ID')`
  - L60 `raise ValueError('History registry has incomplete run identity')`
  - L64 `raise ValueError('History registry count mismatch')`
  - L66 `return result`
  - L72 `return False`
  - L74 `raise ValueError('Registered history row identity changed; reconcile before start')`
  - L75 `return True`
  - L80 `return`
  - L83 `return`
  - L86 `raise ValueError('New run timestamp must include timezone')`
  - L90 `raise ValueError('Historical run identity overlaps new unlinked run; automatic creation blocked')`
- 分支与异常：
  - L22 `if config.table != 'intelligence_runs':`
  - L25 `if len(entries) != report['summary']['unlinked_without_code']:`
  - L30 `if (entry['category'] not in ('duplicate_identity_verified', 'no_exact_match')`
  - L43 `if config.table != 'intelligence_runs':`
  - L46 `if not registry_path().exists():`
  - L47 `if scope in _activated:`
  - L51 `if (data.get('version') != 1 or data.get('doc_id') != config.lookup['doc_id']`
  - L57 `if not isinstance(rid, str) or not rid or rid in result or row.get('run_code'):`
  - L59 `if not all(identity(row)[:3]):`
  - L63 `if len(result) != data['count']:`
  - L71 `if old is None:`
  - L73 `if identity(old) != identity(row):`
  - L79 `if config.table != 'intelligence_runs':`
  - L82 `if not registry:`
  - L85 `if started.tzinfo is None:`
  - L89 `if any(identity(old)[:3] == key for old in registry.values()):`
- 顺序与前置原文候选：
  - 此扫描未命中。

#### `app/intelligence/repository.py`

- 定义及输入参数：
  - L34 `def save_lead_signal(conn, signal: dict):`
  - L81 `def start_intelligence_run(`
  - L116 `def finish_intelligence_run(`
  - L162 `def fail_intelligence_run(`
  - L193 `def research_fda_product(`
  - L261 `def save_signals(`
  - L289 `def run_source(`
- 消费：
  - L1 `import json`
  - L3 `from app.intelligence.collectors.openfda.drugsfda import (`
  - L8 `from app.intelligence.collectors.openfda.ndc import (`
  - L13 `from app.intelligence.collectors.openfda.label import (`
  - L18 `from app.intelligence.collectors.openfda.enforcement import (`
  - L23 `from app.intelligence.collectors.openfda.shortages import (`
  - L28 `from app.intelligence.collectors.openfda.orangebook import (`
- 生产及副作用：
  - L39 `raise ValueError(f"Missing or blank signal field: {key}")`
  - L62 `cur.execute(query, values)`
  - L67 `cur.execute("SELECT id FROM lead_signals WHERE " +`
  - L72 `raise RuntimeError("Upsert did not return an existing signal")`
  - L74 `conn.commit()`
  - L75 `return result`
  - L78 `raise`
  - L87 `cur.execute(`
  - L111 `conn.commit()`
  - L113 `return row[0]`
  - L125 `cur.execute(`
  - L159 `conn.commit()`
  - L169 `cur.execute(`
  - L191 `conn.commit()`
  - L283 `return inserted, updated`
  - L342 `return signals`
  - L363 `return []`
  - L553 `return overall_result`
- 分支与异常：
  - L38 `if not isinstance(signal.get(key), str) or not signal[key].strip():`
  - L44 `mutable = [column for column in columns if column not in keys]`
  - L46 `values = [json.dumps(signal.get(c)) if c in json_columns and signal.get(c) is not None`
  - L47 `else signal.get(c) for c in columns]`
  - L48 `placeholders = ["%s::jsonb" if c in json_columns else "%s" for c in columns]`
  - L64 `if row:`
  - L65 `result = {"id": row[0], "action": "inserted" if row[1] else "updated"}`
  - L66 `else:`
  - L71 `if not row:`
  - L76 `except Exception:`
  - L277 `if action == "inserted":`
  - L280 `elif action == "updated":`
  - L344 `except Exception as exc:`
  - L385 `if not source_record_id:`
  - L396 `if application_number:`
  - L534 `except Exception as exc:`
- 顺序与前置原文候选：
  - L49 `# Column names are constants above, never supplied by the caller.`

#### `app/intelligence/runtime.py`

- 定义及输入参数：
  - L24 `def connect():`
  - L35 `def collect_once():`
  - L64 `def synchronize_once(backlog=False):`
  - L72 `def build_scheduler(mode):`
  - L91 `def run_job(mode):`
  - L103 `def schema_check(conn, *, finish_transaction=True):`
  - L149 `def preflight(remote=False):`
  - L196 `def migrate():`
  - L213 `def status():`
  - L229 `def retry_create(table, row_id):`
  - L248 `def main():`
- 消费：
  - L2 `from __future__ import annotations`
  - L4 `import argparse`
  - L5 `import json`
  - L6 `import logging`
  - L7 `import os`
  - L8 `import signal`
  - L9 `import threading`
  - L10 `import time`
  - L11 `from pathlib import Path`
  - L12 `from zoneinfo import ZoneInfo`
  - L14 `from apscheduler.schedulers.background import BackgroundScheduler`
  - L16 `from app.db import get_connection`
  - L17 `from app.intelligence.crm_sync import TABLES, load_configs, lookup_matches, sync_once`
  - L25 `if not all(os.getenv(name) for name in ('DB_HOST', 'DB_NAME', 'DB_USER', 'DB_PASSWORD')):`
  - L73 `scheduler = BackgroundScheduler(timezone=ZoneInfo(os.getenv('SCHEDULER_TIMEZONE', 'Asia/Shanghai')))`
  - L76 `hours = sorted({int(h.strip()) for h in os.getenv('MARKET_INTELLIGENCE_HOURS', '9,12,21').split(',')})`
  - L82 `seconds = int(os.getenv('CRM_SYNC_INTERVAL_SECONDS', '60'))`
  - L205 `sql = '\n'.join(line for line in path.read_text(encoding='utf-8-sig').splitlines()`
  - L264 `heartbeat = STATE / (os.environ['WORKER_MODE'] + '.heartbeat')`
- 生产及副作用：
  - L26 `raise ValueError('DB_HOST, DB_NAME, DB_USER and DB_PASSWORD are required')`
  - L30 `cur.execute('SET search_path TO public')`
  - L31 `conn.commit()`
  - L32 `return conn`
  - L40 `cur.execute("SELECT pg_try_advisory_lock(hashtext('utide-intelligence:collector')::bigint)")`
  - L42 `return {'busy': True}`
  - L43 `lock_conn.commit()`
  - L46 `cur.execute("UPDATE intelligence_runs SET run_status = 'failed', run_finished_at = clock_timestamp(), "`
  - L49 `lock_conn.commit()`
  - L54 `return result | {'scope': scope.name}`
  - L60 `cur.execute("SELECT pg_advisory_unlock(hashtext('utide-intelligence:collector')::bigint)")`
  - L61 `lock_conn.commit()`
  - L67 `return sync_once(conn, load_configs())`
  - L69 `return consume_scopes(conn)`
  - L78 `raise ValueError('MARKET_INTELLIGENCE_HOURS must contain hours 0..23')`
  - L84 `raise ValueError('CRM_SYNC_INTERVAL_SECONDS must be at least 10')`
  - L87 `raise ValueError('Unknown scheduler mode')`
  - L88 `return scheduler`
  - L96 `return result`
  - L100 `return {'failed': 1}`
  - L118 `cur.execute('SELECT column_name FROM information_schema.columns '`
  - L122 `raise ValueError(f'Schema incomplete for {table}; missing columns: {sorted(missing)}')`
  - L123 `cur.execute("SELECT count(*) FROM lead_signals WHERE source_record_id IS NULL OR btrim(source_record_id) = ''")`
  - L125 `raise ValueError('Legacy signals have missing source IDs; manual reconciliation required')`
  - L126 `cur.execute('SELECT count(*) FROM (SELECT 1 FROM lead_signals GROUP BY product_name, '`
  - L129 `raise ValueError('Duplicate signal keys; manual reconciliation required')`
  - L130 `cur.execute("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgenabled <> 'D' "`
  - L134 `raise ValueError('Missing business code triggers; run migration')`
  - L136 `cur.execute("SELECT array_agg(a.attname ORDER BY k.n) FROM pg_index i "`
  - L144 `raise ValueError(f'Missing required unique indexes for {table}; run migration')`
  - L152 `cur.execute('SET TRANSACTION READ ONLY')`
  - L170 `raise ValueError(f'Duplicate remote business codes in {config.table}')`
  - L173 `cur.execute(f'SELECT wecom_record_id, {TABLES[config.table]} FROM {config.table} '`
  - L187 `raise ValueError(f'Remote {config.table} has unlinked rows without business codes; reconcile before start')`
  - L190 `raise ValueError(f'Remote business code conflicts with database linkage in {config.table}')`
  - L193 `return result`
  - L200 `raise ValueError('Run migration from the standalone release directory')`
  - L203 `cur.execute("SET LOCAL lock_timeout = '10s'")`
  - L206 `if line.strip().upper() not in ('BEGIN;', 'COMMIT;'))`
  - L207 `cur.execute(sql, prepare=False)`
  - L209 `conn.commit()`
  - L210 `return {'migration': 'ok'}`
  - L218 `cur.execute(f'SELECT sync_status, count(*) FROM {table} GROUP BY sync_status')`
  - L220 `cur.execute(f'SELECT id, {TABLES[table]}, sync_status, sync_error FROM {table} '`
  - L226 `return result`
  - L235 `cur.execute("SELECT pg_try_advisory_xact_lock(hashtext('utide-intelligence:sync')::bigint)")`
  - L237 `raise RuntimeError('Synchronizer busy; stop it before retry-create')`
  - L238 `cur.execute(f'SELECT {TABLES[table]}, wecom_record_id FROM {table} WHERE id = %s FOR UPDATE', (row_id,))`
  - L241 `raise ValueError('Record absent locally or already exists remotely; cannot reset creation intent')`
  - L242 `cur.execute(f"UPDATE {table} SET sync_create_attempted_at = NULL, sync_status = 'pending', "`
  - L244 `conn.commit()`
  - L245 `return {'retry_create': table, 'id': row_id}`
  - L265 `return 0 if heartbeat.exists() and time.time() - heartbeat.stat().st_mtime < 120 else 1`
  - L281 `return 0`
  - L297 `return 2`
  - L298 `return 1 if result.get('failed') or result.get('deferred') or result.get('phase') == 'blocked' or result.get('clinical_failed') or result.get('fda_failed') else 0`
  - L305 `return 1`
  - L309 `raise SystemExit(main())`
- 分支与异常：
  - L25 `if not all(os.getenv(name) for name in ('DB_HOST', 'DB_NAME', 'DB_USER', 'DB_PASSWORD')):`
  - L41 `if not cur.fetchone()[0]:`
  - L55 `finally:`
  - L58 `finally:`
  - L66 `if backlog:`
  - L75 `if mode == 'collector':`
  - L77 `if not hours or any(h < 0 or h > 23 for h in hours):`
  - L81 `elif mode == 'sync':`
  - L83 `if seconds < 10:`
  - L86 `else:`
  - L93 `result = collect_once() if mode == 'collector' else synchronize_once()`
  - L94 `log = LOG.warning if result.get('deferred') or result.get('failed') or result.get('phase') == 'blocked' else LOG.info`
  - L97 `except Exception as exc:`
  - L121 `if missing:`
  - L124 `if cur.fetchone()[0]:`
  - L128 `if cur.fetchone()[0]:`
  - L133 `if cur.fetchone()[0] != 2:`
  - L142 `if (code,) not in indexes or (table == 'lead_signals' and`
  - L145 `if finish_transaction:`
  - L155 `if remote:`
  - L159 `if config.provider == 'cli':`
  - L163 `columns = [TABLES[config.table]] + (list(KEYS) if history else [])`
  - L168 `nonempty = [c for c in codes if c]`
  - L169 `if len(nonempty) != len(set(nonempty)):`
  - L180 `if not code:`
  - L181 `if expected is None:`
  - L183 `c: _plain_text_cell_value(row['values'].get(config.fields[c])) for c in KEYS if c in config.fields}`
  - L184 `if is_registered(history, projected):`
  - L189 `elif expected is not None and code != expected:`
  - L199 `if not all(p.exists() for p in paths):`
  - L206 `if line.strip().upper() not in ('BEGIN;', 'COMMIT;'))`
  - L232 `config = next(c for c in load_configs() if c.table == table)`
  - L236 `if not cur.fetchone()[0]:`
  - L240 `if row is None or row[1] or lookup_matches(config, row[0]):`
  - L259 `if args.backlog and args.command != 'sync-once':`
  - L261 `if args.command == 'health':`
  - L262 `if args.table:`
  - L265 `return 0 if heartbeat.exists() and time.time() - heartbeat.stat().st_mtime < 120 else 1`
  - L267 `if args.command in ('collector', 'sync'):`
  - L277 `while not stopped.wait(10):`
  - L279 `finally:`
  - L282 `if args.command == 'preflight':`
  - L284 `elif args.command == 'migrate':`
  - L286 `elif args.command == 'status':`
  - L288 `elif args.command == 'retry-create':`
  - L289 `if not args.table or not args.id or not args.confirm_remote_absent:`
  - L292 `else:`
  - L294 `result = collect_once() if args.command == 'collect-once' else synchronize_once(backlog=args.backlog)`
  - L296 `if result.get('busy'):`
  - L298 `return 1 if result.get('failed') or result.get('deferred') or result.get('phase') == 'blocked' or result.get('clinical_failed') or result.get('fda_failed') else 0`
  - L299 `except Exception as exc:`
  - L303 `detail = str(exc) if isinstance(exc, (ValueError, CliReadError, WeComReadError)) else type(exc).__name__`
  - L308 `if __name__ == '__main__':`
- 顺序与前置原文候选：
  - L44 `# Only this package's collector may use this lock; old collectors must be stopped first.`
  - L98 `# Never log request URLs, tokens, connection strings, or exception payloads.`
  - L230 `"""Explicit operator action after independently confirming the remote create is absent."""`
  - L300 `# Local ValueError messages contain configuration names only; HTTP/DB messages may contain secrets.`

本批文件里我没把握的地方：静态索引无法判定实际部署配置及运行时分支覆盖；关键字可能命中字符串或注释。

#### `app/intelligence/scoped_writer.py`

- 定义及输入参数：
  - L10 `def sync_scope_batch(conn, config, row_ids):`
- 消费：
  - L2 `import os`
  - L3 `import time`
  - L4 `from psycopg.rows import dict_row`
  - L5 `from app.intelligence.crm_sync import TABLES, build_values, sync_linked_batch, RowSyncError`
  - L6 `from app.intelligence.history import guard_new_run`
  - L7 `from app.wecom_client import _plain_text_cell_value, send_add_record`
  - L61 `time.sleep(max(0, min(60, float(os.getenv('CRM_WRITE_INTERVAL_SECONDS', '2')))))`
- 生产及副作用：
  - L13 `raise ValueError('Scoped writer requires CLI and 1..50 rows')`
  - L17 `cur.execute(f'SELECT * FROM {table} WHERE id = ANY(%s) ORDER BY id', (row_ids,))`
  - L19 `conn.commit()`
  - L22 `raise RowSyncError(min(missing), 'Scope source row missing')`
  - L29 `raise RowSyncError(row['id'], 'Missing or duplicate scope business code')`
  - L34 `cur.execute(f'SELECT * FROM {table} WHERE id = %s FOR UPDATE', (snapshot['id'],))`
  - L37 `raise ValueError('Source changed during scope preparation')`
  - L39 `conn.commit()`
  - L42 `raise RowSyncError(row['id'], 'Scope contains nonterminal run')`
  - L46 `raise RowSyncError(row['id'], 'Duplicate remote scope code')`
  - L51 `raise RowSyncError(row['id'], 'Scope creation outcome unknown; manual reconciliation required')`
  - L56 `raise RowSyncError(row['id'], str(exc)) from None`
  - L57 `cur.execute(f"UPDATE {table} SET sync_create_attempted_at = clock_timestamp(), "`
  - L59 `conn.commit()`
  - L63 `cur.execute(f"UPDATE {table} SET wecom_record_id = %s, sync_status = 'pending' "`
  - L69 `raise RuntimeError('Scope remote link could not be persisted; creation intent retained')`
  - L70 `conn.commit()`
  - L72 `return sync_linked_batch(conn, config, row_ids)`
- 分支与异常：
  - L12 `if config.provider != 'cli' or config.table not in TABLES or not 1 <= len(row_ids) <= 50:`
  - L21 `if missing:`
  - L23 `unlinked = [r for r in rows if not r['wecom_record_id']]`
  - L24 `if unlinked:`
  - L28 `if not row[code_column] or row[code_column] in seen_codes:`
  - L36 `if row is None or row[code_column] != snapshot[code_column]:`
  - L38 `if row['wecom_record_id']:`
  - L41 `if table == 'intelligence_runs' and row['run_status'] not in ('success', 'failed'):`
  - L44 `if _plain_text_cell_value(r['values'].get(config.fields[code_column])) == row[code_column]]`
  - L45 `if len(matches) > 1:`
  - L47 `if matches:`
  - L49 `else:`
  - L50 `if row['sync_create_attempted_at']:`
  - L55 `except ValueError as exc:`
  - L60 `if position:`
  - L68 `if cur.rowcount != 1:`
  - L71 `# Returned IDs are durable even if this shared verification is rate limited.`
- 顺序与前置原文候选：
  - 此扫描未命中。

#### `app/intelligence/scopes.py`

- 定义及输入参数：
  - L13 `def scope_directory():`
  - L17 `def database_identity():`
  - L21 `def write_scope(path, data):`
  - L37 `def load_scope(path):`
  - L55 `def begin_scope(conn):`
  - L67 `def seal_scope(conn, path):`
  - L84 `def recover_scopes(conn):`
  - L90 `def completed_ids(conn, table, ids):`
  - L103 `def queue_status():`
  - L110 `def consume_scopes(conn):`
- 消费：
  - L2 `import json`
  - L3 `import os`
  - L4 `import time`
  - L5 `import uuid`
  - L6 `from datetime import datetime`
  - L7 `from pathlib import Path`
  - L18 `return {k: os.getenv(k, '') for k in ('DB_HOST', 'DB_PORT', 'DB_NAME')}`
  - L38 `data = json.loads(path.read_text(encoding='utf-8'))`
  - L141 `batch_size = max(1, min(50, int(os.getenv('CRM_SCOPE_BATCH_SIZE', '50'))))`
  - L142 `budget = max(3, int(os.getenv('CRM_SCOPE_MAX_CLI_REQUESTS', '16')))`
  - L189 `until = time.time() + max(300, int(os.getenv('CRM_SCOPE_RETRY_SECONDS', '3600')))`
  - L191 `until = max(until, float(json.loads(_state_path().read_text())['until']))`
- 生产及副作用：
  - L14 `return Path(__file__).resolve().parents[2] / 'logs' / 'collection-scopes'`
  - L18 `return {k: os.getenv(k, '') for k in ('DB_HOST', 'DB_PORT', 'DB_NAME')}`
  - L40 `raise ValueError('Invalid collection scope state')`
  - L43 `raise ValueError('Invalid scope tables')`
  - L48 `raise ValueError('Invalid scope IDs/checkpoint')`
  - L51 `raise ValueError('Invalid blocked scope ID')`
  - L52 `return data`
  - L57 `cur.execute('SELECT clock_timestamp(), COALESCE(MAX(id), 0) FROM public.intelligence_runs')`
  - L59 `conn.commit()`
  - L64 `return path`
  - L70 `return`
  - L72 `raise ValueError('Collection scope database configuration changed')`
  - L74 `cur.execute('SELECT id FROM public.lead_signals WHERE updated_at >= %s ORDER BY id', (data['started'],))`
  - L76 `cur.execute('SELECT id FROM public.intelligence_runs WHERE id > %s ORDER BY id', (data['before_run_id'],))`
  - L78 `conn.commit()`
  - L92 `return []`
  - L95 `cur.execute(f"SELECT id FROM {table} WHERE id = ANY(%s) AND sync_status = 'synced' "`
  - L99 `conn.commit()`
  - L100 `return result`
  - L107 `return counts`
  - L118 `return {'idle': True, 'cli_requests': 0}`
  - L120 `cur.execute("SELECT pg_try_advisory_lock(hashtext('utide-intelligence:sync')::bigint)")`
  - L122 `conn.commit()`
  - L124 `return {'busy': True}`
  - L132 `return {'idle': True}`
  - L134 `raise ValueError('Scope belongs to another database configuration')`
  - L137 `raise ValueError('Required history registry is missing')`
  - L148 `raise ValueError('Scoped sync requires CLI reader')`
  - L167 `raise ValueError('Row error not part of current scope batch')`
  - L185 `return result | {'phase': data['phase'], 'cli_invocations': usage['used'],`
  - L196 `return result | {'deferred': True, 'retry_at': until, 'error': data['last_error'], 'cli_invocations': usage['used']}`
  - L200 `cur.execute("SELECT pg_advisory_unlock(hashtext('utide-intelligence:sync')::bigint)")`
  - L201 `conn.commit()`
- 分支与异常：
  - L29 `if os.name == 'posix':`
  - L33 `finally:`
  - L39 `if data.get('version') != 1 or data.get('phase') not in ('collecting', 'ready', 'done', 'blocked'):`
  - L41 `if data['phase'] != 'collecting':`
  - L42 `if set(data['ids']) != set(TABLES) or set(data['done']) != set(TABLES):`
  - L46 `if (any(type(x) is not int or x < 1 for x in ids + done) or len(ids) != len(set(ids))`
  - L50 `if any(not str(x).isdigit() or int(x) not in ids for x in blocked):`
  - L69 `if data['phase'] != 'collecting':`
  - L71 `if data.get('database') != database_identity():`
  - L86 `if load_scope(path)['phase'] == 'collecting':`
  - L91 `if not ids:`
  - L93 `changed = 'updated_at' if table == 'lead_signals' else 'run_finished_at'`
  - L116 `ready = [(p, d) for p, d in ready if d['phase'] == 'ready' and d.get('retry_at', 0) <= time.time()]`
  - L117 `if not ready:`
  - L123 `if not locked:`
  - L131 `if data['phase'] != 'ready':`
  - L133 `if data.get('database') != database_identity():`
  - L136 `if data.get('history_required') and not registry_path().exists():`
  - L147 `if config.provider != 'cli':`
  - L149 `remaining = [x for x in data['ids'][table] if x not in set(data['done'][table])`
  - L153 `remaining = [x for x in remaining if x not in set(already)]`
  - L154 `if not remaining:`
  - L157 `if metadata_key not in _validated:`
  - L164 `except RowSyncError as exc:`
  - L166 `if exc.row_id not in ids:`
  - L178 `if all(set(data['done'][t]) == set(data['ids'][t]) for t in TABLES):`
  - L180 `elif all(set(data['done'][t]) | {int(x) for x in data['blocked'][t]} == set(data['ids'][t]) for t in TABLES):`
  - L182 `data['retry_at'] = time.time() + 1800 if data['phase'] != 'done' else 0`
  - L187 `except Exception as exc:`
  - L190 `if _state_path().exists():`
  - L194 `data['last_error'] = str(exc) if isinstance(exc, CliReadError) else type(exc).__name__`
  - L197 `finally:`
- 顺序与前置原文候选：
  - L129 `# Reread after lock acquisition; another consumer may have advanced it.`
  - L193 `# CLI diagnostics are sanitized by the adapter. Never persist raw HTTP/DB errors.`

#### `app/intelligence/service.py`

- 定义及输入参数：
  - L14 `def research_product(`
- 消费：
  - L1 `from app.intelligence.collectors.clinical_trials import (`
  - L6 `from app.intelligence.repository import (`
- 生产及副作用：
  - L80 `raise`
  - L88 `return {`
- 分支与异常：
  - L58 `if action == "inserted":`
  - L61 `elif action == "updated":`
  - L73 `except Exception as exc:`
  - L85 `if signal.get("priority_level") == "high"`
- 顺序与前置原文候选：
  - 此扫描未命中。

#### 本批文件里我没把握的地方
本批为机械定位，实际调用关系、隐式分支及部署加载情况需另行核验。

### 补充第 4 批（10 个）

#### `app/mail/auto_save.py`

- 定义及输入参数：
  - L23 `def _b64u_json(value):`
  - L28 `def _signature(key, payload):`
  - L32 `def _b64u(raw):`
  - L36 `def verify_save_grant(headers, actor, now=None, *, intents=('save','no_save')):`
  - L73 `def grant_allows_saving(headers, actor, now=None):`
  - L78 `def grant_task(headers, actor, now=None):`
  - L83 `def verify_send_grant(headers, actor, now=None):`
  - L86 `def issue_mail_review(context,draft_id,snapshot):`
  - L95 `def issue_operation_review(context,intent,scope):`
  - L104 `def issue_batch_review(context, job_id, approval_hash):`
  - L113 `def verify_batch_send_grant(headers,actor,now=None):`
- 消费：
  - L8 `import base64`
  - L9 `import hashlib`
  - L10 `import hmac`
  - L11 `import json`
  - L12 `import re`
  - L13 `import time`
  - L15 `from app.access_control import bridge_key`
- 生产及副作用：
  - L25 `return json.loads(base64.urlsafe_b64decode(value + padding).decode('utf-8'))`
  - L29 `return hmac.new(key, f'{CONTEXT}\n{payload}'.encode('utf-8'), hashlib.sha256).digest()`
  - L33 `return base64.urlsafe_b64encode(raw).decode().rstrip('=')`
  - L37 `"""Return a verified grant dict or None. Never raises; never echoes token material."""`
  - L39 `return None`
  - L42 `return None`
  - L48 `return None`
  - L51 `return None`
  - L54 `return None`
  - L56 `return None`
  - L58 `return None`
  - L61 `return None`
  - L64 `return None`
  - L66 `return None`
  - L69 `return None`
  - L70 `return claims`
  - L75 `return bool(grant and grant['intent'] == 'save')`
  - L80 `return grant['task'] if grant else None`
  - L84 `return verify_save_grant({'x-utide-grant':(headers or {}).get('x-utide-send-grant')},actor,now,intents=('send',))`
  - L93 `return 'v1.'+payload+'.'+_b64u(_signature(bridge_key(),payload))`
  - L96 `if intent!='cleanup_review':raise ValueError('Unknown operation review')`
  - L101 `return 'v1.'+payload+'.'+_b64u(_signature(bridge_key(),payload))`
  - L105 `# A read-only review proof, not permission to send. Bound to the trusted session.`
  - L111 `return 'v1.'+payload+'.'+_b64u(_signature(bridge_key(),payload))`
  - L114 `grant=verify_save_grant({'x-utide-grant':(headers or {}).get('x-utide-batch-send-grant')},actor,now,intents=('batch_send',))`
  - L116 `if not isinstance(scope,dict) or set(scope)!= {'send_batch_id','approval_hash'}:return None`
  - L117 `if not isinstance(scope['send_batch_id'],str) or not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',scope['send_batch_id']):return None`
  - L118 `if not isinstance(scope['approval_hash'],str) or not re.fullmatch(r'[0-9a-f]{64}',scope['approval_hash']):return None`
  - L119 `return grant`
- 分支与异常：
  - L38 `if not actor:`
  - L41 `if not isinstance(token, str) or not TOKEN_RE.match(token):`
  - L47 `if not hmac.compare_digest(_b64u(expected), provided):`
  - L50 `except Exception:`
  - L52 `now = time.time() if now is None else now`
  - L53 `if not isinstance(claims, dict) or claims.get('v') != 1:`
  - L55 `if claims.get('actor') != actor:`
  - L57 `if claims.get('intent') not in intents:`
  - L60 `if not isinstance(exp, int) or not isinstance(iat, int):`
  - L63 `if iat / 1000 > now + MAX_CLOCK_SKEW or exp / 1000 <= now:`
  - L65 `if exp <= iat or exp - iat > 3600000:`
  - L68 `if not isinstance(claims.get(field), str) or not claims[field] or len(claims[field]) > 512:`
  - L80 `return grant['task'] if grant else None`
  - L96 `if intent!='cleanup_review':raise ValueError('Unknown operation review')`
  - L116 `if not isinstance(scope,dict) or set(scope)!= {'send_batch_id','approval_hash'}:return None`
  - L117 `if not isinstance(scope['send_batch_id'],str) or not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',scope['send_batch_id']):return None`
  - L118 `if not isinstance(scope['approval_hash'],str) or not re.fullmatch(r'[0-9a-f]{64}',scope['approval_hash']):return None`
- 顺序与前置原文候选：
  - L37 `"""Return a verified grant dict or None. Never raises; never echoes token material."""`
  - L62 `# exp/iat are milliseconds; convert before comparing with time.time() seconds.`
  - L105 `# A read-only review proof, not permission to send. Bound to the trusted session.`

#### `app/mail/batch_preview.py`

- 定义及输入参数：
  - L12 `def customer_conflicts(principal,rows):`
  - L47 `def fuzzy_name(value):`
  - L61 `def customer_suspicions(principal,rows):`
  - L114 `def label(value):`
  - L119 `def summarize(rows,conflicts,crm_checked,suspected=None,fuzzy_checked=True):`
- 消费：
  - L2 `import re`
  - L3 `import unicodedata`
  - L4 `from collections import Counter`
  - L5 `from difflib import SequenceMatcher`
  - L6 `from psycopg.rows import dict_row`
  - L7 `from psycopg.types.json import Jsonb`
  - L8 `from app.db import get_connection`
  - L9 `from app.leads.service import LeadService`
- 生产及副作用：
  - L17 `if not inputs: return {}`
  - L20 `cur.execute('SET TRANSACTION READ ONLY')`
  - L21 `cur.execute("SET LOCAL statement_timeout='5s'")`
  - L24 `cur.execute(r'''WITH uploaded AS (SELECT row_number,name_key,snapshot_key,email FROM jsonb_to_recordset(%s)`
  - L32 `cur.execute("SELECT to_regclass(format('%I.wecom_customer_snapshot',current_schema())) AS snapshot_table")`
  - L34 `cur.execute('''WITH uploaded AS (SELECT row_number,name_key,snapshot_key,email FROM jsonb_to_recordset(%s)`
  - L44 `return result`
  - L50 `if len(text)>255: return ''`
  - L57 `if len(key)<4 or key in {'pharma','biotech','medical','trading','healthcare','医药','制药'}: return ''`
  - L58 `return key`
  - L62 `"""Bounded server-only candidate names; return just uploaded row numbers and owner names."""`
  - L72 `if not inputs: return {}`
  - L75 `cur.execute('SET TRANSACTION READ ONLY')`
  - L76 `cur.execute("SET LOCAL statement_timeout='2s'")`
  - L77 `cur.execute('''WITH uploaded AS (SELECT row_number,name_key,prefix,snapshot_prefix FROM jsonb_to_recordset(%s)`
  - L87 `raise ValueError('相近客户候选过多，请人工核实。')`
  - L89 `cur.execute("SELECT to_regclass(format('%I.wecom_customer_snapshot',current_schema())) AS snapshot_table")`
  - L91 `cur.execute('''WITH uploaded AS (SELECT row_number,name_key,prefix,snapshot_prefix FROM jsonb_to_recordset(%s)`
  - L101 `raise ValueError('相近客户候选过多，请人工核实。')`
  - L111 `return result`
  - L116 `return re.sub(r'([\\`*_\[\]<>])',r'\\\1',text)`
  - L135 `if not issues: return f'读取到{len(rows)}条客户记录，请继续发送处理要求。'`
  - L136 `return f'读取到{len(rows)}条客户记录，其中：\n\n'+'\n'.join(issues)+'\n\n请继续发送处理要求。'`
- 分支与异常：
  - L15 `snapshot_key=''.join(c.casefold() for c in unicodedata.normalize('NFKC',r['input'].get('company_name','')) if c.isalnum()),`
  - L17 `if not inputs: return {}`
  - L33 `if cur.fetchone()['snapshot_table']:`
  - L43 `if owner and owner not in names: names.append(owner)`
  - L50 `if len(text)>255: return ''`
  - L54 `while tokens and tokens[-1] in suffixes: tokens.pop()`
  - L57 `if len(key)<4 or key in {'pharma','biotech','medical','trading','healthcare','医药','制药'}: return ''`
  - L67 `if key:`
  - L69 `prefix=''.join(c for c in raw.lower() if c.isalnum())[:3]`
  - L70 `snapshot_prefix=''.join(c.casefold() for c in raw if c.isalnum())[:3]`
  - L72 `if not inputs: return {}`
  - L86 `if any(n>25 for n in Counter(r['row_number'] for r in found).values()):`
  - L90 `if cur.fetchone()['snapshot_table']:`
  - L100 `if any(n>25 for n in Counter(r['row_number'] for r in found).values()):`
  - L107 `if not candidate or SequenceMatcher(None,keys[row['row_number']],candidate,autojunk=False).ratio()<0.86: continue`
  - L110 `if owner and owner not in owners: owners.append(owner)`
  - L124 `if row.get('error'): issues.append(f'- **{company}**：{label(row["error"])}')`
  - L125 `if row['row_number'] in conflicts:`
  - L127 `detail=f'跟进销售为{owners}，具体事宜可与他核实。' if owners else '跟进销售暂未明确，请联系管理员核实。'`
  - L129 `elif row['row_number'] in (suspected or {}):`
  - L131 `detail=f'跟进销售为{owners}，请与他核实是否为同一家公司。' if owners else '跟进销售暂未明确，请联系管理员核实是否为同一家公司。'`
  - L133 `if crm_checked is False: issues.append('- CRM客户查重暂未完成，请稍后核实。')`
  - L134 `elif crm_checked is True and not fuzzy_checked: issues.append('- 名称相近客户核查暂未完成，请人工核实。')`
  - L135 `if not issues: return f'读取到{len(rows)}条客户记录，请继续发送处理要求。'`
- 顺序与前置原文候选：
  - L1 `"""Read-only upload summary. Cross-owner lookup exposes existence and salesperson names only."""`
  - L22 `# Match the supplied company exactly after whitespace/case normalization, or an exact contact email.`
  - L48 `"""Conservative comparison key only; never treat this key as a confirmed identity."""`
  - L62 `"""Bounded server-only candidate names; return just uploaded row numbers and owner names."""`

#### `app/mail/batch_store.py`

- 定义及输入参数：
  - L10 `class BatchStore:`
  - L12 `def lock(self, actor, mailbox, batch_id, wait=False):`
  - L29 `def create(self, actor, mailbox, filename, preview):`
  - L45 `def get(self, actor, mailbox, batch_id):`
  - L56 `def edit(self, actor, mailbox, batch_id, item_id, version, subject, body, exclude=False):`
  - L68 `def set_batch(self, actor, mailbox, batch_id, state, snapshot=None, confirmation=None, binding_hash=None):`
  - L76 `def link_saved(self,actor,mailbox,batch_id,item_id,version,old_id,new_id,subject,body,steps):`
  - L91 `def set_item(self, actor, mailbox, batch_id, item_id, **values):`
  - L102 `def claim_confirmation(self, actor, mailbox, digest):`
  - L110 `def find_confirmation(self, actor, mailbox, digest):`
- 消费：
  - L2 `from contextlib import contextmanager`
  - L3 `import uuid`
  - L4 `from fastapi import HTTPException`
  - L5 `from psycopg.rows import dict_row`
  - L6 `from psycopg.types.json import Jsonb`
  - L7 `from app.db import get_connection`
- 生产及副作用：
  - L17 `conn.execute("SET lock_timeout='5s'")`
  - L18 `conn.execute('SELECT pg_advisory_lock(hashtextextended(%s,0))',(key,))`
  - L21 `acquired=conn.execute('SELECT pg_try_advisory_lock(hashtextextended(%s,0))',(key,)).fetchone()[0]`
  - L22 `conn.commit()`
  - L24 `if not acquired: raise ValueError('批次正在处理，请稍后查看状态。')`
  - L27 `if acquired: conn.execute('SELECT pg_advisory_unlock(hashtextextended(%s,0))',(key,))`
  - L32 `cur.execute('''INSERT INTO mail_batches(id,actor_userid,mailbox,filename,sheet,file_hash)`
  - L37 `cur.execute('SELECT id FROM mail_batches WHERE actor_userid=%s AND mailbox=%s AND file_hash=%s AND sheet=%s',`
  - L39 `return str(cur.fetchone()['id'])`
  - L41 `cur.execute('''INSERT INTO mail_batch_items(batch_id,row_number,input,state,error)`
  - L43 `return batch_id`
  - L48 `raise HTTPException(400,'批次编号无效') from None`
  - L50 `cur.execute('SELECT * FROM mail_batches WHERE id=%s AND actor_userid=%s AND mailbox=%s',(batch_id,actor,mailbox))`
  - L52 `if not batch: raise HTTPException(404,'未找到本人邮件批次')`
  - L53 `cur.execute('SELECT * FROM mail_batch_items WHERE batch_id=%s ORDER BY row_number',(batch_id,))`
  - L54 `return dict(batch,items=[dict(r) for r in cur.fetchall()])`
  - L58 `cur.execute('''SELECT id FROM mail_batches WHERE id=%s AND actor_userid=%s AND mailbox=%s`
  - L60 `if not cur.fetchone(): raise ValueError('批次正在处理或不存在。')`
  - L61 `cur.execute('''UPDATE mail_batch_items i SET subject=%s,body=%s,state=%s,action_id=NULL,version=version+1,updated_at=NOW()`
  - L65 `if not cur.fetchone(): raise ValueError('行已变更或不可编辑，请重新查看。')`
  - L66 `cur.execute("UPDATE mail_batches SET state='ready',confirmation=NULL,snapshot=NULL,expires_at=NULL,updated_at=NOW() WHERE id=%s",(batch_id,))`
  - L70 `conn.execute('''UPDATE mail_batches SET state=%s,snapshot=%s,confirmation=%s,binding_hash=%s,`
  - L79 `row=conn.execute('''UPDATE mail_batch_items i`
  - L89 `if not row:raise ValueError('草稿已保存，但批次关联已变化，请重新查询；不要重复保存。')`
  - L93 `if not values or set(values)-allowed: raise ValueError('非法行状态字段')`
  - L97 `result=conn.execute(f'''UPDATE mail_batch_items i SET {assignments},updated_at=NOW()`
  - L100 `if result.rowcount!=1: raise ValueError('批次行不存在。')`
  - L104 `cur.execute('''UPDATE mail_batches SET state='saving',updated_at=NOW()`
  - L108 `return dict(row) if row else None`
  - L112 `cur.execute('SELECT * FROM mail_batches WHERE actor_userid=%s AND mailbox=%s AND confirmation=%s',`
  - L115 `return dict(row) if row else None`
- 分支与异常：
  - L16 `if wait:`
  - L20 `else:`
  - L24 `if not acquired: raise ValueError('批次正在处理，请稍后查看状态。')`
  - L26 `finally:`
  - L27 `if acquired: conn.execute('SELECT pg_advisory_unlock(hashtextextended(%s,0))',(key,))`
  - L36 `if not row:`
  - L47 `except (ValueError,TypeError,AttributeError):`
  - L52 `if not batch: raise HTTPException(404,'未找到本人邮件批次')`
  - L60 `if not cur.fetchone(): raise ValueError('批次正在处理或不存在。')`
  - L64 `(subject,body,'excluded' if exclude else 'suggested',batch_id,actor,mailbox,item_id,version))`
  - L65 `if not cur.fetchone(): raise ValueError('行已变更或不可编辑，请重新查看。')`
  - L72 `WHEN %s::text IS NULL THEN NULL ELSE expires_at END,updated_at=NOW()`
  - L74 `(state,Jsonb(snapshot) if snapshot is not None else None,confirmation,binding_hash,state,confirmation,batch_id,actor,mailbox))`
  - L89 `if not row:raise ValueError('草稿已保存，但批次关联已变化，请重新查询；不要重复保存。')`
  - L93 `if not values or set(values)-allowed: raise ValueError('非法行状态字段')`
  - L100 `if result.rowcount!=1: raise ValueError('批次行不存在。')`
  - L108 `return dict(row) if row else None`
  - L115 `return dict(row) if row else None`
- 顺序与前置原文候选：
  - L77 `"""CAS only the saved item's association; a failed link must never trigger another APPEND."""`
  - L94 `# Column names are from the fixed allowlist, never caller-provided SQL.`

#### `app/mail/batch_xlsx.py`

- 定义及输入参数：
  - L13 `def name_key(value):`
  - L17 `def normalize_contact(data):`
  - L49 `class MappingNeeded(ValueError):`
  - L53 `def header_key(value):`
  - L66 `def _read_workbook(content, filename):`
  - L74 `def xml(name):`
  - L112 `def inspect_workbook(content,filename,sheet=None,offset=0,limit=20):`
  - L124 `def parse_batch_xlsx(content,filename,sheet=None,*,mapping=None,header_row=None):`
- 消费：
  - L2 `import hashlib`
  - L3 `import ipaddress`
  - L4 `import io`
  - L5 `import posixpath`
  - L6 `import re`
  - L7 `import zipfile`
  - L8 `import xml.etree.ElementTree as ET`
  - L9 `from collections import Counter`
  - L10 `from pathlib import PurePosixPath`
  - L11 `from urllib.parse import urlsplit`
- 生产及副作用：
  - L1 `"""Bounded XLSX contact preview. Does not execute formulas or external links."""`
  - L14 `return ' '.join(value.split()).casefold()`
  - L20 `if not result['company_name']:raise ValueError('缺少公司名称，请补充。')`
  - L23 `raise ValueError('邮箱格式无效，请核实。')`
  - L28 `raise ValueError('官网地址无效。')`
  - L31 `else:raise ValueError('请提供公司官网域名。')`
  - L32 `return dict(result,email=email,website=website)`
  - L54 `return ''.join(ch for ch in str(value).strip().casefold() if not ch.isspace() and ch not in '_-:：()（）')`
  - L68 `raise ValueError('请使用8MB以内的xlsx文件。')`
  - L73 `raise ValueError('压缩内容超过限制或条目重复。')`
  - L77 `raise ValueError('不支持外部实体。')`
  - L78 `return ET.fromstring(data)`
  - L89 `raise ValueError('工作表引用无效。')`
  - L95 `raise ValueError('请将公式转换为值后上传。')`
  - L97 `if not re.fullmatch(r'[A-Z]{1,3}[1-9][0-9]*',ref): raise ValueError('单元格坐标无效。')`
  - L101 `if len(value)>6000: raise ValueError('单元格内容最多6000字。')`
  - L104 `if len(rows)>5000: raise ValueError('每张工作表最多读取5000个非空行。')`
  - L106 `if not tables: raise ValueError('工作表为空。')`
  - L107 `return tables`
  - L109 `raise ValueError('无法读取xlsx工作簿，请检查文件。') from exc`
  - L114 `if sheet is not None and sheet not in tables:raise ValueError('未找到所选工作表。')`
  - L116 `if type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=20:raise ValueError('预览范围无效')`
  - L118 `return {'sheets':[{'name':name,'row_count':len(values),'columns':list(dict.fromkeys(col for _,cells in values for col in cells))[:50]} for name,values in tables.items()],`
  - L127 `raise MappingNeeded('存在多张非空工作表，请指定工作表：'+'、'.join(tables))`
  - L129 `if selected not in tables:raise ValueError('未找到所选工作表。')`
  - L137 `if not headers:raise MappingNeeded('前20行未找到公司名称表头，请核对。')`
  - L138 `if len(headers)>1:raise MappingNeeded('前20行发现多处客户表头，请核对实际表头与数据区。')`
  - L140 `if len(set(columns.values()))!=len(columns):raise MappingNeeded('表头存在重复字段列，请核对公司名称、邮箱等列。')`
  - L143 `raise ValueError('映射必须包含公司名称列')`
  - L145 `raise ValueError('映射字段无效或同一列被重复使用')`
  - L148 `raise ValueError('映射包含不存在的列')`
  - L149 `if type(header_row) is not int or header_row<0:raise ValueError('请指定真实表头行，0表示无表头')`
  - L151 `if header is None:raise ValueError('指定表头行不存在')`
  - L161 `if len(result)>=100: raise ValueError('每张表最多100位联系人。')`
  - L177 `if data.pop('_research_context_invalid',False):raise ValueError('公司调查目标或岗位字段无效。')`
  - L194 `if not result: raise ValueError('没有联系人数据行。')`
  - L196 `return dict(sheet=selected,rows=result,counts=dict(Counter(r['state'] for r in result)),`
- 分支与异常：
  - L20 `if not result['company_name']:raise ValueError('缺少公司名称，请补充。')`
  - L22 `if email and not re.fullmatch(r'[^\s<>@,;\x00-\x1f]+@[^\s<>@,;\x00-\x1f]+\.[^\s<>@,;\x00-\x1f]+',email):`
  - L25 `if website:`
  - L27 `if parts.scheme not in ('http','https') or '.' not in host or parts.username or parts.password or any(c.isspace() for c in website):`
  - L30 `except ValueError:pass`
  - L31 `else:raise ValueError('请提供公司官网域名。')`
  - L54 `return ''.join(ch for ch in str(value).strip().casefold() if not ch.isspace() and ch not in '_-:：()（）')`
  - L67 `if not isinstance(filename,str) or not filename.lower().endswith('.xlsx') or len(content)>MAX_BYTES:`
  - L72 `if len(entries)>1000 or sum(i.file_size for i in entries)>32*1024*1024 or len(set(z.namelist()))!=len(entries):`
  - L76 `if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():`
  - L80 `if 'xl/sharedStrings.xml' in z.namelist():`
  - L87 `path=posixpath.normpath(target.lstrip('/') if target.startswith('/') else 'xl/'+target)`
  - L88 `if r.get('TargetMode')=='External' or not path.startswith('xl/worksheets/'):`
  - L94 `if cell.find('m:f',NS) is not None:`
  - L97 `if not re.fullmatch(r'[A-Z]{1,3}[1-9][0-9]*',ref): raise ValueError('单元格坐标无效。')`
  - L99 `if cell.get('t')=='s': value=strings[int(value)]`
  - L100 `elif cell.get('t')=='inlineStr': value=''.join(t.text or '' for t in cell.findall('.//m:t',NS))`
  - L101 `if len(value)>6000: raise ValueError('单元格内容最多6000字。')`
  - L103 `if any(cells.values()): rows.append((int(row.get('r',len(rows)+1)),cells))`
  - L104 `if len(rows)>5000: raise ValueError('每张工作表最多读取5000个非空行。')`
  - L105 `if rows: tables[s.get('name')]=rows`
  - L106 `if not tables: raise ValueError('工作表为空。')`
  - L108 `except (zipfile.BadZipFile,KeyError,IndexError,ET.ParseError,TypeError,OverflowError) as exc:`
  - L114 `if sheet is not None and sheet not in tables:raise ValueError('未找到所选工作表。')`
  - L116 `if type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=20:raise ValueError('预览范围无效')`
  - L120 `'next_offset':offset+len(rows) if offset+len(rows)<len(tables[selected]) else None,`
  - L126 `if sheet is None and len(tables)!=1:`
  - L129 `if selected not in tables:raise ValueError('未找到所选工作表。')`
  - L131 `if mapping is None:`
  - L134 `if number>20:break`
  - L135 `columns={col:HEADER_ALIASES[header_key(value)] for col,value in cells.items() if header_key(value) in HEADER_ALIASES}`
  - L136 `if 'company_name' in columns.values():headers.append((index,number,columns))`
  - L137 `if not headers:raise MappingNeeded('前20行未找到公司名称表头，请核对。')`
  - L138 `if len(headers)>1:raise MappingNeeded('前20行发现多处客户表头，请核对实际表头与数据区。')`
  - L140 `if len(set(columns.values()))!=len(columns):raise MappingNeeded('表头存在重复字段列，请核对公司名称、邮箱等列。')`
  - L141 `else:`
  - L142 `if not isinstance(mapping,dict) or not mapping or len(mapping)>20 or 'company_name' not in mapping:`
  - L144 `if set(mapping)-set(ALIASES.values()) or len(set(mapping.values()))!=len(mapping):`
  - L147 `if any(not isinstance(col,str) or not re.fullmatch(r'[A-Z]{1,3}',col) or col not in known_columns for col in mapping.values()):`
  - L149 `if type(header_row) is not int or header_row<0:raise ValueError('请指定真实表头行，0表示无表头')`
  - L150 `header=-1 if header_row==0 else next((index for index,(number,_) in enumerate(rows) if number==header_row),None)`
  - L151 `if header is None:raise ValueError('指定表头行不存在')`
  - L153 `header_cells={} if header<0 else rows[header][1]`
  - L159 `if not any(data.values()): continue`
  - L161 `if len(result)>=100: raise ValueError('每张表最多100位联系人。')`
  - L169 `target_roles=[role.strip() for role in re.split(r'[;,，；]',data.get('target_roles','')) if role.strip()])`
  - L171 `except ValueError:`
  - L177 `if data.pop('_research_context_invalid',False):raise ValueError('公司调查目标或岗位字段无效。')`
  - L180 `if not data['email']:error='邮箱待补充，可先调查或生成无收件人草稿。'`
  - L181 `if data['email'] and data['email'] in seen:`
  - L185 `if name_key(original['input']['company_name'])!=name_key(data['company_name']):`
  - L188 `else: state='duplicate'`
  - L189 `except ValueError as exc: state,error='invalid',str(exc)`
  - L190 `if error=='请提供公司名、有效联系人邮箱及资料来源。': error='邮箱格式无效，请核实。'`
  - L193 `if state=='ready' and data['email']: seen[data['email']]=item`
  - L194 `if not result: raise ValueError('没有联系人数据行。')`
  - L195 `fingerprint=content if mapping is None else content+repr((selected,header_row,sorted(mapping.items()))).encode('utf-8')`
- 顺序与前置原文候选：
  - L18 `"""Mail research accepts a company before its recipient is known; no CRM registration."""`
  - L50 `"""Safe workbook, but choosing columns/sheet requires semantic inspection."""`

#### `app/mail/cleanup.py`

- 定义及输入参数：
  - L16 `def fingerprint(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()`
  - L18 `class CleanupAction(BaseModel):`
  - L26 `class CleanupRepository:`
  - L27 `def list(self,actor,address,q,limit):`
  - L31 `def expire(self,actor,address):`
  - L36 `def guard(self,actor,address,draft):`
  - L46 `def observe(self,actor,address,draft,state,folder):`
  - L57 `class CleanupService:`
  - L58 `def __init__(self,root=None,pilot=None,repository=None):`
  - L61 `def path(self,actor,identifier):`
  - L65 `def current(self,p,address,identifier):`
  - L81 `def handle(self,principal,request,grant=None,context=None):`
  - L155 `def report(self,job,context=None):`
- 消费：
  - L2 `from contextlib import contextmanager`
  - L3 `from datetime import datetime,timezone`
  - L4 `from email import policy`
  - L5 `from email.parser import BytesParser`
  - L6 `import hashlib,json,os,re,time,uuid`
  - L7 `from pathlib import Path`
  - L8 `from typing import Literal`
  - L9 `from fastapi import HTTPException`
  - L10 `from pydantic import BaseModel,ConfigDict,Field`
  - L11 `from app.db import get_connection`
  - L12 `from app.document_files import save as save_json,ROOT as FILE_ROOT`
  - L13 `from app.mail.pilot import PilotService,exact_draft_candidates,quote_folder`
  - L14 `from app.mail.draft_recovery import uidvalidity`
  - L104 `job=json.loads(path.read_text())`
  - L114 `job=json.loads(path.read_text())`
- 生产及副作用：
  - L1 `"""Explicit version-bound MOVE to Trash. Historical and send ledgers are retained."""`
  - L16 `def fingerprint(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()`
  - L29 `rows=conn.execute("SELECT id,payload->>'subject',created_at FROM mail_pilot_actions WHERE actor_userid=%s AND mailbox=%s AND state='draft_created' AND payload->>'subject' ILIKE %s ORDER BY created_at DESC LIMIT %s",(actor,address,'%'+q+'%',limit)).fetchall()`
  - L30 `return [{'draft_id':str(r[0]),'subject':r[1],'created_at':r[2].isoformat()} for r in rows]`
  - L33 `rows=conn.execute("UPDATE mail_pilot_actions SET state='cancelled',result='expired_pending',updated_at=NOW() WHERE actor_userid=%s AND mailbox=%s AND state='pending' AND expires_at<=NOW() RETURNING id",(actor,address)).fetchall()`
  - L34 `return len(rows)`
  - L37 `# Same lock namespace as SMTP claim: MOVE and send cannot claim together.`
  - L39 `key=f'mail-send:{actor}:{address}:{draft}'`
  - L40 `conn.execute('SELECT pg_advisory_lock(hashtextextended(%s,0))',(key,));conn.commit()`
  - L42 `row=conn.execute("SELECT 1 FROM mail_send_actions WHERE actor_userid=%s AND mailbox=%s AND draft_id=%s AND state IN ('sending','outcome_unknown') LIMIT 1",(actor,address,draft)).fetchone()`
  - L43 `if row:raise ValueError('发送正在执行或结果不明，不能清理')`
  - L45 `finally:conn.execute('SELECT pg_advisory_unlock(hashtextextended(%s,0))',(key,))`
  - L48 `row=conn.execute('SELECT result FROM mail_pilot_actions WHERE id=%s AND actor_userid=%s AND mailbox=%s FOR UPDATE',(draft,actor,address)).fetchone()`
  - L49 `if not row:raise ValueError('草稿归属已变化')`
  - L52 `if not isinstance(data,dict):raise ValueError('原收据结构未知')`
  - L54 `conn.execute('UPDATE mail_pilot_actions SET result=%s,updated_at=NOW() WHERE id=%s AND actor_userid=%s AND mailbox=%s',`
  - L63 `if p.is_symlink() or not p.resolve().is_relative_to(self.root.resolve()):raise ValueError('Unsafe cleanup path')`
  - L64 `return p`
  - L67 `if row['state']!='draft_created':raise ValueError('仅可清理已创建、可核对的本人草稿')`
  - L71 `if box.select(quote_folder(folder),readonly=True)[0]!='OK':raise ValueError('草稿箱不可读')`
  - L74 `return {'draft_id':str(identifier),'uid':uid.decode(),'uidvalidity':validity,`
  - L83 `if not p or p.userid!=principal.userid:raise HTTPException(403,'身份已变化')`
  - L86 `return {'type':'result','state':'expired_pending_cancelled','count':self.repo.expire(p.userid,address),`
  - L93 `return {'type':'result','state':'cleanup_candidates','items':items,'message':'仅列本人系统生成草稿；unverified不能当作仍存在。未移动。'}`
  - L95 `if not data.draft_ids or len(set(data.draft_ids))!=len(data.draft_ids):raise ValueError('请选择不重复的本人草稿')`
  - L100 `return self.report(job,context)`
  - L101 `if not data.job_id or data.draft_ids:raise ValueError('请指定清理任务')`
  - L103 `if not path.is_file():raise HTTPException(404,'未找到本人的清理任务')`
  - L105 `if job['actor']!=p.userid or job['mailbox']!=address:raise HTTPException(403,'清理任务归属变化')`
  - L106 `if data.action=='status':return self.report(job)`
  - L108 `if not grant or grant.get('intent')!='cleanup' or grant.get('actor')!=p.userid or grant.get('scope')!=scope:raise HTTPException(403,'请本人确认这批草稿移入垃圾箱')`
  - L111 `except FileExistsError:return {'type':'result','state':'executing','message':'清理执行中或曾中断；请查结果，不重复移动。'}`
  - L115 `if job['state']!='preview':return self.report(job)`
  - L116 `if job['expires_at']<=time.time():raise ValueError('清理预览已过期')`
  - L122 `if not fresh or fresh.userid!=p.userid or self.pilot.authorize(fresh,'write')!=address:raise ValueError('邮箱权限已变化')`
  - L125 `if current!=item:raise ValueError('草稿版本变化；未移动')`
  - L127 `if b'MOVE' not in {c.upper() if isinstance(c,bytes) else c.upper().encode() for c in box.capabilities}:raise ValueError('服务器不支持安全MOVE；请手工移入垃圾箱')`
  - L133 `if status!='OK' or len(trash)!=1 or trash[0]==folder:raise ValueError('无法唯一确认垃圾箱')`
  - L134 `if box.select(quote_folder(folder),readonly=False)[0]!='OK' or uidvalidity(box)!=item['uidvalidity']:raise ValueError('草稿箱版本变化')`
  - L137 `if uid.decode()!=item['uid'] or hashlib.sha256(raw.replace(b'\r\n',b'\n')).hexdigest()!=item['raw_hash']:raise ValueError('草稿已变化')`
  - L141 `if status!='OK':raise RuntimeError('MOVE未明确成功')`
  - L147 `save_json(path,job);return self.report(job)`
  - L153 `job['state']='completed';save_json(path,job);return self.report(job)`
  - L163 `return result`
- 分支与异常：
  - L43 `if row:raise ValueError('发送正在执行或结果不明，不能清理')`
  - L45 `finally:conn.execute('SELECT pg_advisory_unlock(hashtextextended(%s,0))',(key,))`
  - L49 `if not row:raise ValueError('草稿归属已变化')`
  - L51 `except (ValueError,TypeError):data={'historical_receipt':row[0]}`
  - L52 `if not isinstance(data,dict):raise ValueError('原收据结构未知')`
  - L59 `self.root=Path(root) if root is not None else FILE_ROOT/'mail_operations'`
  - L63 `if p.is_symlink() or not p.resolve().is_relative_to(self.root.resolve()):raise ValueError('Unsafe cleanup path')`
  - L67 `if row['state']!='draft_created':raise ValueError('仅可清理已创建、可核对的本人草稿')`
  - L71 `if box.select(quote_folder(folder),readonly=True)[0]!='OK':raise ValueError('草稿箱不可读')`
  - L77 `finally:`
  - L78 `if box:`
  - L80 `except Exception:pass`
  - L83 `if not p or p.userid!=principal.userid:raise HTTPException(403,'身份已变化')`
  - L85 `if data.action=='expire_pending':`
  - L88 `if data.action=='list':`
  - L92 `except Exception:items.append({**row,'mailbox_state':'unverified'})`
  - L94 `if data.action=='preview':`
  - L95 `if not data.draft_ids or len(set(data.draft_ids))!=len(data.draft_ids):raise ValueError('请选择不重复的本人草稿')`
  - L101 `if not data.job_id or data.draft_ids:raise ValueError('请指定清理任务')`
  - L103 `if not path.is_file():raise HTTPException(404,'未找到本人的清理任务')`
  - L105 `if job['actor']!=p.userid or job['mailbox']!=address:raise HTTPException(403,'清理任务归属变化')`
  - L106 `if data.action=='status':return self.report(job)`
  - L108 `if not grant or grant.get('intent')!='cleanup' or grant.get('actor')!=p.userid or grant.get('scope')!=scope:raise HTTPException(403,'请本人确认这批草稿移入垃圾箱')`
  - L111 `except FileExistsError:return {'type':'result','state':'executing','message':'清理执行中或曾中断；请查结果，不重复移动。'}`
  - L115 `if job['state']!='preview':return self.report(job)`
  - L116 `if job['expires_at']<=time.time():raise ValueError('清理预览已过期')`
  - L122 `if not fresh or fresh.userid!=p.userid or self.pilot.authorize(fresh,'write')!=address:raise ValueError('邮箱权限已变化')`
  - L125 `if current!=item:raise ValueError('草稿版本变化；未移动')`
  - L127 `if b'MOVE' not in {c.upper() if isinstance(c,bytes) else c.upper().encode() for c in box.capabilities}:raise ValueError('服务器不支持安全MOVE；请手工移入垃圾箱')`
  - L130 `if isinstance(line,bytes) and b'\\trash' in line.lower().split(b')',1)[0]:`
  - L132 `if match:trash.append((match[1] or match[2]).decode('ascii'))`
  - L133 `if status!='OK' or len(trash)!=1 or trash[0]==folder:raise ValueError('无法唯一确认垃圾箱')`
  - L134 `if box.select(quote_folder(folder),readonly=False)[0]!='OK' or uidvalidity(box)!=item['uidvalidity']:raise ValueError('草稿箱版本变化')`
  - L137 `if uid.decode()!=item['uid'] or hashlib.sha256(raw.replace(b'\r\n',b'\n')).hexdigest()!=item['raw_hash']:raise ValueError('草稿已变化')`
  - L141 `if status!='OK':raise RuntimeError('MOVE未明确成功')`
  - L144 `except Exception:`
  - L145 `job['state']='outcome_unknown' if attempted else 'stopped'`
  - L148 `finally:`
  - L149 `if box:`
  - L151 `except Exception:pass`
  - L154 `finally:lock.unlink(missing_ok=True)`
  - L160 `if context and context.get('actor')==job['actor'] and job['state']=='preview':`
- 顺序与前置原文候选：
  - 此扫描未命中。

#### `app/mail/draft_html.py`

- 定义及输入参数：
  - L9 `class _TextMap(HTMLParser):`
  - L13 `def __init__(self,source):`
  - L21 `def position(self):`
  - L25 `def boundary(self):`
  - L29 `def handle_starttag(self,tag,attrs):`
  - L37 `def handle_startendtag(self,tag,attrs):`
  - L41 `def handle_endtag(self,tag):`
  - L46 `def add(self,text,start,end=None):`
  - L55 `def handle_data(self,data):self.add(data,self.position())`
  - L57 `def entity(self,name,prefix):`
  - L62 `def handle_entityref(self,name):self.entity(name,'&')`
  - L63 `def handle_charref(self,name):self.entity(name,'&#')`
  - L66 `def text(self):return ''.join(self.chars)`
  - L69 `def _canonical(text):return ' '.join(text.split())`
  - L72 `def _check_layout(current,proposed,opcodes,new):`
  - L97 `def update_html(source,current,proposed):`
- 消费：
  - L2 `from difflib import SequenceMatcher`
  - L3 `from bisect import bisect_right`
  - L4 `from html import escape, unescape`
  - L5 `from html.parser import HTMLParser`
  - L6 `import re`
- 生产及副作用：
  - L14 `if len(source)>100000:raise ValueError('HTML too large')`
  - L23 `return self.starts[line-1]+column`
  - L31 `raise ValueError('Active HTML is not editable')`
  - L47 `if any(tag in self.stack for tag in ('head','style')):return`
  - L49 `if self.node>5000:raise ValueError('HTML too fragmented')`
  - L66 `def text(self):return ''.join(self.chars)`
  - L69 `def _canonical(text):return ' '.join(text.split())`
  - L76 `if len(before)!=len(after):raise ValueError('Line layout changes require mailbox editing')`
  - L80 `raise ValueError('Indentation changes cannot be mapped safely')`
  - L88 `if old_line(i)!=new_line(j):raise ValueError('Word moved between lines')`
  - L90 `raise ValueError('Whitespace changes cannot be mapped safely')`
  - L92 `if a<b and old_line(a)!=old_line(b-1):raise ValueError('Edit spans multiple paragraphs')`
  - L93 `if c<d and new_line(c)!=new_line(d-1):raise ValueError('Edit spans multiple paragraphs')`
  - L94 `if a<b and c<d and old_line(a)!=new_line(c):raise ValueError('Changed paragraph layout')`
  - L101 `raise ValueError('Plain and HTML content differ')`
  - L103 `raise ValueError('Preformatted HTML and plain layout differ')`
  - L104 `if proposed==current:return source`
  - L113 `if not old:raise ValueError('No HTML insertion anchor')`
  - L115 `if anchor is None or anchor[3]:raise ValueError('Protected HTML insertion anchor')`
  - L120 `if any(v[3] for v in locations):raise ValueError('Link text changes require mailbox review')`
  - L128 `if start<previous:raise ValueError('Overlapping HTML edits')`
  - L133 `raise ValueError('HTML edit could not preserve visible content')`
  - L134 `return result`
- 分支与异常：
  - L1 `"""Edit mapped visible words while preserving existing HTML markup, never render it."""`
  - L14 `if len(source)>100000:raise ValueError('HTML too large')`
  - L26 `if self.chars and not self.chars[-1].isspace():`
  - L30 `if tag in ('script','iframe','object','embed','form','textarea','input') or any(k.lower().startswith('on') for k,_ in attrs):`
  - L32 `if tag=='pre' or any(k=='style' and re.search(r'white-space\s*:\s*pre',v or '',re.I) for k,v in attrs):`
  - L34 `if tag in self.blocks:self.boundary()`
  - L35 `if tag not in self.voids:self.stack.append(tag)`
  - L39 `if tag not in self.voids:self.handle_endtag(tag)`
  - L42 `if tag in self.blocks:self.boundary()`
  - L43 `if tag in self.stack:`
  - L47 `if any(tag in self.stack for tag in ('head','style')):return`
  - L49 `if self.node>5000:raise ValueError('HTML too fragmented')`
  - L52 `self.locations.append((start if end is not None else start+index,`
  - L53 `end if end is not None else start+index+1,self.node,'a' in self.stack))`
  - L59 `if self.source[end:end+1]==';':end+=1`
  - L76 `if len(before)!=len(after):raise ValueError('Line layout changes require mailbox editing')`
  - L79 `if re.search(pattern,a).group()!=re.search(pattern,b).group():`
  - L86 `if op=='equal':`
  - L88 `if old_line(i)!=new_line(j):raise ValueError('Word moved between lines')`
  - L89 `if i+1<b and current[old[i].end():old[i+1].start()]!=proposed[new[j].end():new[j+1].start()]:`
  - L91 `else:`
  - L92 `if a<b and old_line(a)!=old_line(b-1):raise ValueError('Edit spans multiple paragraphs')`
  - L93 `if c<d and new_line(c)!=new_line(d-1):raise ValueError('Edit spans multiple paragraphs')`
  - L94 `if a<b and c<d and old_line(a)!=new_line(c):raise ValueError('Changed paragraph layout')`
  - L100 `if _canonical(mapped.text)!=_canonical(current):`
  - L102 `if mapped.preformatted and mapped.text.strip('\n')!=current.strip('\n'):`
  - L104 `if proposed==current:return source`
  - L110 `if op=='equal':continue`
  - L111 `replacement=escape(proposed[new[c].start():new[d-1].end()],quote=False).replace('\n','<br>') if c<d else ''`
  - L112 `if a==b:`
  - L113 `if not old:raise ValueError('No HTML insertion anchor')`
  - L114 `anchor=mapped.locations[old[a].start()] if a<len(old) else mapped.locations[old[-1].end()-1]`
  - L115 `if anchor is None or anchor[3]:raise ValueError('Protected HTML insertion anchor')`
  - L116 `start=anchor[0] if a<len(old) else anchor[1]`
  - L117 `edits.append((start,start,replacement+' ' if a<len(old) else ' '+replacement))`
  - L119 `locations=[v for v in mapped.locations[old[a].start():old[b-1].end()] if v is not None]`
  - L120 `if any(v[3] for v in locations):raise ValueError('Link text changes require mailbox review')`
  - L125 `edits.append((start,end,replacement if index==0 else ''))`
  - L128 `if start<previous:raise ValueError('Overlapping HTML edits')`
  - L132 `if _canonical(_TextMap(result).text)!=_canonical(proposed):`
- 顺序与前置原文候选：
  - L1 `"""Edit mapped visible words while preserving existing HTML markup, never render it."""`
  - L73 `"""Only edit words within existing logical lines; never silently lose layout edits."""`

#### `app/mail/setup.py`

- 定义及输入参数：
  - L19 `def init_store():`
  - L25 `def key_file(name, factory):`
  - L37 `def bridge_key():`
  - L42 `def db():`
  - L55 `def base_url():`
  - L64 `def authorized(actor):`
  - L71 `def issue(actor):`
  - L82 `def token_actor(token, consume=False):`
  - L97 `def saved_account(actor):`
  - L112 `def _write_account(actor, payload):`
  - L121 `def save_account(token, password, signature, history_days=None):`
  - L126 `def save_credentials(actor, password, signature=None):`
  - L152 `def signature_pair(actor):`
  - L162 `def set_signature(actor, signature):`
  - L176 `def clear_signature(actor):`
  - L186 `def resolve_signature(actor, body):`
- 消费：
  - L2 `import hashlib`
  - L3 `import html`
  - L4 `import imaplib`
  - L5 `import json`
  - L6 `import os`
  - L7 `from pathlib import Path`
  - L8 `import secrets`
  - L9 `import sqlite3`
  - L10 `import time`
  - L11 `from contextlib import contextmanager`
  - L12 `from urllib.parse import urlsplit`
  - L13 `from cryptography.fernet import Fernet`
  - L31 `return path.read_bytes()`
  - L34 `return path.read_bytes()`
  - L56 `value = os.getenv('MAIL_SETUP_PUBLIC_URL', '').rstrip('/')`
  - L105 `return json.loads(cipher.decrypt(path.read_bytes()))`
- 生产及副作用：
  - L31 `return path.read_bytes()`
  - L34 `return path.read_bytes()`
  - L38 `return key_file('bridge.key', lambda: secrets.token_urlsafe(32).encode()).decode()`
  - L49 `conn.execute('CREATE TABLE IF NOT EXISTS invitations (digest TEXT PRIMARY KEY, actor TEXT, expires INTEGER)')`
  - L60 `raise ValueError('个人邮箱配置页面尚未开放：请管理员配置可访问的独立HTTPS地址。请勿在聊天中发送授权码。')`
  - L61 `return value`
  - L67 `raise ValueError('此账号未配置自助邮箱绑定')`
  - L76 `conn.execute('DELETE FROM invitations WHERE actor=? OR expires<?', (actor, time.time()))`
  - L77 `conn.execute('INSERT INTO invitations VALUES (?,?,?)',`
  - L79 `return origin + '/#' + token  # Fragment never enters server access logs.`
  - L84 `raise ValueError('链接无效或已过期，请回机器人重新申请。')`
  - L87 `conn.execute('BEGIN IMMEDIATE')`
  - L88 `row = conn.execute('SELECT actor, expires FROM invitations WHERE digest=?', (digest,)).fetchone()`
  - L90 `raise ValueError('链接无效或已过期，请回机器人重新申请。')`
  - L93 `conn.execute('DELETE FROM invitations WHERE digest=?', (digest,))`
  - L94 `return row[0]`
  - L100 `raise ValueError('未绑定邮箱')`
  - L103 `return None`
  - L105 `return json.loads(cipher.decrypt(path.read_bytes()))`
  - L123 `return save_credentials(actor, password, signature)`
  - L131 `raise ValueError('请填写有效授权码。')`
  - L138 `raise ValueError('邮箱连接验证失败。请核对授权码和IMAP是否已开启。') from None`
  - L149 `return {'sync_status':'not_requested','message':'邮箱凭据验证通过，已保存，未导入历史邮件。实时服务启用连接后记录新增收发邮件；草稿不代表已发送。'}`
  - L157 `return None`
  - L159 `return (text, None) if text else None`
  - L165 `raise ValueError('签名不能为空；如需取消请直接说明取消签名。')`
  - L167 `raise ValueError(f'签名超过{SIGNATURE_MAX_LENGTH}字。')`
  - L170 `raise ValueError('尚未绑定邮箱，无法设置签名。')`
  - L173 `return saved['address']`
  - L180 `return None`
  - L183 `return saved['address']`
  - L189 `return body`
  - L196 `return (cleaned + '\n\n' + text) if text else cleaned`
- 分支与异常：
  - L30 `except FileExistsError:`
  - L49 `conn.execute('CREATE TABLE IF NOT EXISTS invitations (digest TEXT PRIMARY KEY, actor TEXT, expires INTEGER)')`
  - L51 `finally:`
  - L58 `if (url.scheme != 'https' or not url.hostname or url.hostname in ('localhost', '127.0.0.1', '::1')`
  - L66 `if actor not in account_configs():`
  - L83 `if not isinstance(token, str) or len(token) > 128:`
  - L89 `if not row or row[1] < time.time():`
  - L92 `if consume:`
  - L99 `if actor not in account_configs():`
  - L102 `if not path.exists():`
  - L130 `if not isinstance(password, str) or not 1 <= len(password) <= 512:`
  - L137 `except Exception:`
  - L139 `finally:`
  - L141 `except Exception: pass`
  - L143 `final_signature = existing.get('signature') if signature is None else signature`
  - L146 `if final_signature:`
  - L156 `except ValueError:`
  - L159 `return (text, None) if text else None`
  - L164 `if not isinstance(signature, str) or not signature.strip():`
  - L166 `if len(signature) > SIGNATURE_MAX_LENGTH:`
  - L169 `if not saved:`
  - L179 `if not saved:`
  - L188 `if not isinstance(body, str) or SIGNATURE_PLACEHOLDER not in body:`
  - L192 `except ValueError:`
  - L196 `return (cleaned + '\n\n' + text) if text else cleaned`
- 顺序与前置原文候选：
  - 此扫描未命中。

本批文件里我没把握的地方：静态索引无法判定实际部署配置及运行时分支覆盖；关键字可能命中字符串或注释。

#### `app/mail/setup_api.py`

61 行。以下是机械定位项，未命中不代表不存在。

- L26 定义 `security_headers`，参数 `request, call_next`

- L31 定义 `page`，参数 ``

- L38 定义 `submit`，参数 `operation: str, request: Request`

- L41 条件 `request.headers.get('origin') != mail_setup.base_url()`

- L44 条件 `not auth.startswith('Bearer ')`

- L47 条件 `operation == 'info'`

- L50 条件 `operation != 'save'`

- L54 条件 `len(data) > 24000`

- L58 异常 `ValueError`

- L60 异常 `Exception`

- L19 `async function call(path,body){const r=await fetch(path,{method:'POST',headers:{'Authorization':'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify(body)});return r.json();}`

- L27 `return JSONResponse({'error':'网页绑定已停用，请联系管理员在服务器终端绑定邮箱。'}, status_code=410)`

- L33 `return HTMLResponse(PAGE.replace('NONCE', nonce), headers={`

- L42 `raise ValueError('请求来源无效。')`

- L44 `if not auth.startswith('Bearer '): raise ValueError('链接无效。')`

- L49 `return {'address': account_configs()[actor]['address']}`

- L50 `if operation != 'save': raise ValueError('不支持的操作。')`

- L54 `if len(data) > 24000: raise ValueError('请求过大。')`

- L57 `return await run_in_threadpool(mail_setup.save_account, token, payload.get('password'), payload.get('signature'), None)`

- L59 `return JSONResponse({'error': str(exc)}, status_code=400)`

- L61 `return JSONResponse({'error': '配置失败，请重新申请链接或联系管理员。'}, status_code=400)`

#### `app/mail/store.py`

309 行。以下是机械定位项，未命中不代表不存在。

- L13 定义 `fingerprint`，参数 `value`

- L17 定义 `MailStore`

- L18 定义 `target_snapshot`，参数 `self, p, kind, target_id`

- L19 条件 `kind not in {'lead', 'customer', 'business_lead'} or not isinstance(target_id, int) or target_id < 1`

- L23 条件 `kind == 'business_lead'`

- L33 条件 `kind == 'lead'`

- L36 条件 `not row`

- L40 条件 `row['outreach_owner_userid'] != p.userid`

- L49 条件 `not row`

- L52 条件 `row['salesperson_userid'] != p.salesperson_id`

- L71 条件 `resolved != (kind, target_id)`

- L78 定义 `same_target`，参数 `self, p, left, right`

- L83 定义 `match`，参数 `self, p, sender, recipients, direction`

- L84 条件 `direction == 'sent'`

- L87 条件 `('ai_crm', 'read_own') in p.permissions or p.all('ai_crm', 'read')`

- L91 条件 `('crm', 'read_own') in p.permissions or p.all('crm', 'read')`

- L102 异常 `HTTPException`

- L104 条件 `len(resolved) == 1`

- L106 定义 `match_thread`，参数 `self, conn, p, mailbox, refs`

- L107 条件 `not refs`

- L116 条件 `not self.message_visible(p, row)`

- L118 条件 `len(targets) == 1`

- L120 定义 `propose`，参数 `self, row`

- L127 条件 `existing and (not (existing['state'] in ('cancelled', 'failed') or (existing['state'] == 'pending' and existing['expires_at'] < datetime.now(timezone.utc))))`

- L130 条件 `existing`

- L140 条件 `linked and (not payload.get('reply_id'))`

- L144 条件 `not payload.get('reply_id')`

- L145 条件 `not linked or not other.get('target_kind') or (not other.get('target_id'))`

- L146 条件 `canonical(cur, other['target_kind'], other['target_id']) != resolved`

- L147 条件 `other.get('to', '').strip().lower() != payload.get('to', '').strip().lower()`

- L149 条件 `str(active['id']) == payload.get('edit_id') and active['actor_userid'] == row['actor_userid'] and (active['state'] == 'draft_created')`

- L159 定义 `action`，参数 `self, p, mailbox, digest`

- L163 条件 `row`

- L165 定义 `receipt_diagnostics`，参数 `self, p, mailbox, digest`

- L180 条件 `match`

- L181 条件 `match`

- L183 定义 `draft`，参数 `self, p, mailbox, action_id`

- L187 条件 `not row`

- L191 定义 `draft_links`，参数 `self, actor, mailbox, action_ids`

- L193 条件 `not action_ids`

- L194 条件 `len(action_ids) > 100`

- L219 条件 `not leaves`

- L220 条件 `len(leaves) != 1 or leaves[0]['depth'] >= 32`

- L227 定义 `claim`，参数 `self, p, mailbox, digest`

- L234 定义 `finish`，参数 `self, p, mailbox, digest, state, result`

- L239 定义 `mark_replaced`，参数 `self, p, mailbox, action_id`

- L244 定义 `cancel_pending`，参数 `self, p, mailbox, action_id`

- L251 定义 `list_messages`，参数 `self, p, mailbox, before_id=0`

- L259 定义 `message_visible`，参数 `self, p, row`

- L262 条件 `kind`

- L265 异常 `HTTPException`

- L268 定义 `message`，参数 `self, p, mailbox, message_id`

- L272 条件 `not row`

- L276 定义 `linked_replies`，参数 `self, p, mailbox, message_id`

- L278 条件 `not message_id`

- L286 定义 `request_sync`，参数 `self, p, mailbox, folders, days, expected_database=None`

- L287 条件 `days`

- L289 条件 `expected_database`

- L291 条件 `cur.fetchone()[0] != expected_database`

- L302 定义 `status`，参数 `self, p, mailbox`

- L14 `return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()`

- L20 `raise ValueError('请选择明确客户或线索。')`

- L37 `raise HTTPException(404, '未找到可访问目标')`

- L41 `raise HTTPException(404, '仅可操作本人目标')`

- L50 `raise HTTPException(404, '未找到可访问目标')`

- L53 `raise HTTPException(404, '仅可操作本人目标')`

- L74 `return dict(kind=kind, id=target_id, owner=owner, addresses=addresses,`

- L81 `return a['canonical_target']==b['canonical_target']`

- L103 `return None,None`

- L104 `return next(iter(resolved)) if len(resolved)==1 else (None,None)`

- L108 `return None, None`

- L116 `if not self.message_visible(p,row): return None,None`

- L118 `return next(iter(targets)) if len(targets)==1 else (None,None)`

- L129 `return dict(existing), False`

- L131 `cur.execute("UPDATE mail_pilot_actions SET state='cancelled',dedupe_hash=%s,updated_at=NOW() WHERE id=%s",`

- L151 `raise ValueError('此沟通已有待确认或已创建草稿；请修改原草稿或核对未明结果。')`

- L152 `cur.execute('''INSERT INTO mail_pilot_actions`

- L157 `return dict(cur.fetchone()), True`

- L163 `return dict(row) if row else None`

- L178 `return {'own_states': states, 'live_pending_rows': pending,`

- L188 `raise HTTPException(404, '未找到本人草稿')`

- L189 `return dict(row)`

- L193 `if not action_ids:return {}`

- L194 `if len(action_ids)>100:raise ValueError('草稿关联查询过多。')`

- L225 `return result`

- L229 `cur.execute('''UPDATE mail_pilot_actions SET state='creating',updated_at=NOW()`

- L232 `return cur.fetchone() is not None`

- L236 `cur.execute('''UPDATE mail_pilot_actions SET state=%s,result=%s,updated_at=NOW()`

- L241 `cur.execute('''UPDATE mail_pilot_actions SET state='cancelled',result='replaced',updated_at=NOW()`

- L246 `cur.execute('''UPDATE mail_pilot_actions SET state='cancelled',updated_at=NOW()`

- L249 `return cur.fetchone() is not None`

- L257 `return rows`

- L264 `return True`

- L266 `return False`

- L273 `raise HTTPException(404, '未找到可访问邮件')`

- L274 `return dict(row)`

- L278 `if not message_id: return []`

- L284 `return [dict(row) for row in cur.fetchall()]`

- L292 `raise ValueError('历史导入目标数据库不一致，未修改任务。')`

- L296 `cur.execute('''INSERT INTO mail_pilot_sync(actor_userid,mailbox,folder,since_date,backfill,requested)`

- L298 `DO UPDATE SET since_date=EXCLUDED.since_date,uidvalidity=NULL,last_uid=0,backfill=TRUE,requested=TRUE,last_error=NULL''',`

- L309 `return dict(sync=sync, drafts=[dict(r) for r in cur.fetchall()])`

#### `app/mappings/fda_503b_facilities.py`

59 行。以下是机械定位项，未命中不代表不存在。

- L57 条件 `os.getenv(_env)`

- L51 约束候选原文：`# Optional until configured; the linking flow validates these before any writes.`

- L57 `if os.getenv(_env):`

- L58 `FDA_503B_FIELD_MAP[_key] = os.getenv(_env)`

#### 本批文件里我没把握的地方
本批为机械定位，实际调用关系、隐式分支及部署加载情况需另行核验。

### 补充第 5 批（10 个）

#### `app/mappings/lead_screening_results.py`

237 行。以下是机械定位项，未命中不代表不存在。

- L9 `'outreach_segment': os.getenv('WECOM_LEAD_SCREENING_SEGMENT_FIELD_ID'),`

- L10 `'email_send_count': os.getenv('WECOM_LEAD_SCREENING_SEND_COUNT_FIELD_ID'),`

- L11 `'email_delivery_status': os.getenv('WECOM_LEAD_SCREENING_DELIVERY_STATUS_FIELD_ID'),`

- L12 `'email_reply_status': os.getenv('WECOM_LEAD_SCREENING_REPLY_STATUS_FIELD_ID'),`

- L13 `'last_email_sent_at': os.getenv('WECOM_LEAD_SCREENING_LAST_SENT_AT_FIELD_ID'),`

- L14 `'next_action': os.getenv('WECOM_LEAD_SCREENING_NEXT_ACTION_FIELD_ID'),`

- L15 `'next_followup_at': os.getenv('WECOM_LEAD_SCREENING_NEXT_FOLLOWUP_FIELD_ID'),`

- L16 `'outreach_owner_userid': os.getenv('WECOM_LEAD_SCREENING_OWNER_FIELD_ID'),`

- L17 `'do_not_contact': os.getenv('WECOM_LEAD_SCREENING_DO_NOT_CONTACT_FIELD_ID'),`

- L18 `'contact_source_url': os.getenv('WECOM_LEAD_SCREENING_CONTACT_SOURCE_FIELD_ID'),`

- L19 `'outreach_campaign': os.getenv('WECOM_LEAD_SCREENING_CAMPAIGN_FIELD_ID'),`

- L20 `"ai_priority_score": os.getenv(`

- L23 `"ai_closed_customer_similarity": os.getenv(`

- L26 `"ai_similar_customer_archetype": os.getenv(`

- L29 `"ai_similarity_reasons": os.getenv(`

- L32 `"ai_channel_role": os.getenv(`

- L35 `"ai_recommended_outreach_angle": os.getenv(`

- L38 `"ai_high_value_customer_similarity": os.getenv(`

- L41 `"ai_expected_value_band": os.getenv(`

- L44 `"ai_repeat_purchase_potential": os.getenv(`

- L47 `"ai_channel_value_potential": os.getenv(`

- L50 `"ai_end_customer_value_potential": os.getenv(`

- L53 `"ai_value_potential_score": os.getenv(`

- L56 `"ai_value_reasons": os.getenv(`

- L59 `"ai_attribution_confidence": os.getenv(`

- L62 `"outreach_status": os.getenv(`

- L65 `"outreach_channel": os.getenv(`

- L68 `"contacted_at": os.getenv(`

- L71 `"responded_at": os.getenv(`

- L74 `"response_sentiment": os.getenv(`

- L77 `"qualified_response": os.getenv(`

- L80 `"outcome_notes": os.getenv(`

- L83 `"contact_name": os.getenv("WECOM_LEAD_SCREENING_CONTACT_NAME_FIELD_ID"),`

- L84 `"contact_email": os.getenv("WECOM_LEAD_SCREENING_CONTACT_EMAIL_FIELD_ID"),`

- L85 `"contact_phone": os.getenv("WECOM_LEAD_SCREENING_CONTACT_PHONE_FIELD_ID"),`

- L86 `"contact_whatsapp": os.getenv(`

- L89 `"linkedin_url": os.getenv(`

- L92 `"company_website": os.getenv("WECOM_LEAD_SCREENING_COMPANY_WEBSITE_FIELD_ID"),`

- L93 `"company_address": os.getenv(`

- L96 `"ai_outreach_email_subject": os.getenv("WECOM_LEAD_SCREENING_EMAIL_SUBJECT_FIELD_ID"),`

- L97 `"ai_outreach_email_body": os.getenv("WECOM_LEAD_SCREENING_EMAIL_BODY_FIELD_ID"),`

- L102 `"market_intelligence_code": os.getenv(`

- L105 `"market_intelligence_record_ids": os.getenv(`

- L235 `LEAD_SCREENING_FIELD_MAP['fda_record_ids'] = os.getenv(`

#### `app/screening/candidate_screening_runner.py`

353 行。以下是机械定位项，未命中不代表不存在。

- L28 定义 `fetch_candidates`，参数 `conn, ids=None, limit=None`

- L42 条件 `ids`

- L55 条件 `limit is not None`

- L64 定义 `candidate_code`，参数 `candidate`

- L68 定义 `build_candidate_prompt`，参数 `candidate`

- L70 条件 `candidate.get('crm_customer_id')`

- L107 定义 `screen_candidate`，参数 `client, candidate`

- L116 条件 `text.startswith('```')`

- L118 条件 `text.startswith('json')`

- L125 条件 `candidate.get('crm_customer_id')`

- L127 条件 `candidate.get('crm_customer_id')`

- L148 定义 `save_result`，参数 `conn, candidate, result`

- L158 条件 `profile and profile not in evidence`

- L194 条件 `existing`

- L201 条件 `source_name and source_name.casefold() not in {item.casefold() for item in sources}`

- L309 定义 `main`，参数 ``

- L318 条件 `not 1 <= args.workers <= 8`

- L320 条件 `args.top is not None and args.top <= 0`

- L324 条件 `args.ids`

- L342 异常 `Exception`

- L346 条件 `not args.no_sync`

- L347 条件 `not WECOM_WEBHOOK_URL`

- L352 条件 `__name__ == '__main__'`

- L25 `WECOM_WEBHOOK_URL = os.getenv("WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL")`

- L61 `return cursor.fetchall()`

- L65 `return f"{candidate['source']}-{candidate['source_external_id']}"`

- L75 `return f"""`

- L145 `return validate_v2_result(result)`

- L207 `UPDATE lead_screening_results`

- L216 `UPDATE customer_candidates`

- L230 `return existing[0], existing[1]`

- L236 `INSERT INTO lead_screening_results (`

- L292 `UPDATE customer_candidates`

- L306 `return row`

- L348 `raise RuntimeError("WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL is not configured")`

#### `app/screening/lead_screening_runner.py`

1086 行。以下是机械定位项，未命中不代表不存在。

- L18 条件 `not MODEL_NAME`

- L234 定义 `get_client`，参数 ``

- L235 条件 `not KIMI_API_KEY`

- L242 条件 `KIMI_BASE_URL`

- L248 定义 `fetch_signals`，参数 `conn, ids`

- L296 定义 `fetch_top_signals`，参数 `conn, limit, minimum_priority='high'`

- L303 条件 `minimum_priority not in priority_filters`

- L398 定义 `already_screened`，参数 `conn, lead_signal_id, company_name`

- L418 定义 `attach_signal_to_existing_screening`，参数 `conn, signal`

- L436 条件 `not existing`

- L445 条件 `source_name and source_name.casefold() not in {item.casefold() for item in current_sources}`

- L463 定义 `find_existing_crm_customer`，参数 `conn, company_name`

- L465 条件 `not company_name or not company_name.strip()`

- L492 定义 `build_user_prompt`，参数 `signal`

- L495 条件 `raw_data is not None`

- L592 定义 `clean_product_fields`，参数 `result, signal`

- L608 条件 `not isinstance(item, str)`

- L613 条件 `detected_product and item.lower() == detected_product.lower()`

- L648 条件 `not isinstance(item, str)`

- L653 条件 `not item`

- L658 条件 `any((term in lower for term in invalid_terms))`

- L662 条件 `detected_product and lower == detected_product.lower()`

- L676 定义 `validate_v2_result`，参数 `result`

- L678 条件 `not isinstance(score, (int, float)) or isinstance(score, bool)`

- L680 条件 `not 0 <= score <= 100`

- L684 条件 `not isinstance(value_score, (int, float)) or isinstance(value_score, bool)`

- L690 条件 `not 0 <= value_score <= 100`

- L723 条件 `result.get(field) not in allowed`

- L728 条件 `result.get('ai_lead_tier') not in {'S', 'A', 'B'}`

- L734 定义 `screen_signal`，参数 `client, signal`

- L751 条件 `text.startswith('```')`

- L754 条件 `text.startswith('json')`

- L769 定义 `insert_screening_result`，参数 `conn, signal, result`

- L775 条件 `crm_customer`

- L777 条件 `crm_customer`

- L781 条件 `crm_customer`

- L928 定义 `main`，参数 ``

- L966 条件 `not 1 <= args.workers <= 8`

- L972 条件 `args.ids`

- L980 条件 `args.top <= 0`

- L1002 条件 `company_key in seen_companies`

- L1010 条件 `already_screened(conn, lead_signal_id, company_name)`

- L1014 条件 `existing`

- L1057 异常 `Exception`

- L1064 条件 `not args.no_sync`

- L1065 条件 `not WECOM_WEBHOOK_URL`

- L1085 条件 `__name__ == '__main__'`

- L17 `MODEL_NAME = os.getenv("LEAD_SCREENING_MODEL")`

- L19 `raise RuntimeError("LEAD_SCREENING_MODEL is not configured.")`

- L21 `KIMI_API_KEY = os.getenv("KIMI_API_KEY")`

- L22 `KIMI_BASE_URL = os.getenv("KIMI_BASE_URL")`

- L24 `WECOM_WEBHOOK_URL = os.getenv(`

- L28 `PROMPT_VERSION = os.getenv("LEAD_SCREENING_PROMPT_VERSION", "V3")`

- L175 `If no specific related product is supported, return [].`

- L185 `customers. For C or Exclude leads, always return empty email subject and body`

- L236 `raise RuntimeError("KIMI_API_KEY is not configured.")`

- L245 `return OpenAI(**kwargs)`

- L293 `return [row_by_id[row_id] for row_id in ids if row_id in row_by_id]`

- L304 `raise ValueError(f"Unsupported minimum priority: {minimum_priority}")`

- L395 `return fetch_signals(conn, ids)`

- L415 `return cur.fetchone() is not None`

- L437 `return None`

- L451 `UPDATE lead_screening_results`

- L460 `return existing[0], existing[1]`

- L466 `return None`

- L489 `return cur.fetchone()`

- L501 `return f"""`

- L602 约束候选原文：`# For V1, exact product match must be the detected named product.`

- L619 约束候选原文：`# Related opportunities must be explicit named products.`

- L673 `return result`

- L679 `raise ValueError("ai_priority_score must be a number from 0 to 100")`

- L681 `raise ValueError("ai_priority_score must be between 0 and 100")`

- L687 `raise ValueError(`

- L691 `raise ValueError(`

- L724 `raise ValueError(`

- L732 `return result`

- L766 `return result`

- L779 约束候选原文：`# Existing CRM customers must never receive a new-business outreach draft.`

- L799 `INSERT INTO lead_screening_results (`

- L925 `return row`

- L1066 `raise RuntimeError(`

#### `app/sync_common.py`

58 行。以下是机械定位项，未命中不代表不存在。

- L1 定义 `mark_sync_success`，参数 `conn, table_name, row_id, wecom_record_id=None`

- L8 条件 `wecom_record_id`

- L37 定义 `mark_sync_failed`，参数 `conn, table_name, row_id, error_message`

- L11 `UPDATE {table_name}`

- L24 `UPDATE {table_name}`

- L46 `UPDATE {table_name}`

#### `app/tools/intelligence.py`

121 行。以下是机械定位项，未命中不代表不存在。

- L4 定义 `search_intelligence`，参数 `product_name: str=None, company_name: str=None, signal_category: str=None, signal_source: str=None, jurisdiction: str=None, limit: int=20`

- L19 条件 `product_name`

- L27 条件 `company_name`

- L35 条件 `signal_category`

- L43 条件 `signal_source`

- L51 条件 `jurisdiction`

- L61 条件 `conditions`

- L118 `return results`

#### `app/wecom_smartsheet_roundtrip_test.py`

65 行。以下是机械定位项，未命中不代表不存在。

- L43 条件 `not text_fields`

- L44 `raise SystemExit("测试表没有文本字段，无法做闭环测试")`

#### `modules/iqs_search/browserless.mjs`

79 行。以下是机械定位项，未命中不代表不存在。

- L4 `const MAX_HTML_BYTES=2*1024*1024;`

- L5 `const RENDER_BODY={`

- L6 `bestAttempt:true,`

- L7 `waitForTimeout:1500,`

- L8 `rejectResourceTypes:['image','media','font'],`

- L9 `rejectRequestPattern:[`

- L16 `function failure(code){return Object.assign(new Error(code),{code});}`

- L18 `function validEndpoint(value){`

- L19 `try{`

- L20 `const endpoint=new URL(value);`

- L21 `if(!['http:','https:'].includes(endpoint.protocol)||endpoint.username||endpoint.password`

- L22 `||endpoint.search||endpoint.hash||!['','/'].includes(endpoint.pathname))return null;`

- L23 `return endpoint;`

- L24 `}catch{return null;}`

- L27 `function samePublicTarget(target,finalUrl,ip){`

- L29 `try{actual=new URL(finalUrl||target);}catch{return false;}`

- L30 `const expected=new URL(target);`

- L31 `const host=url=>url.hostname.toLowerCase().replace(/^www\./,'');`

- L32 `if(!['http:','https:'].includes(actual.protocol)||host(actual)!==host(expected)`

- L33 `||actual.username||actual.password)return false;`

- L34 `if(ip){`

- L35 `const address=String(ip).replace(/^\[|\]$/g,'');`

- L36 `if(!publicAddress(address))return false;`

- L38 `return true;`

- L42 `if(!response.body)return '';`

- L43 `const reader=response.body.getReader();const chunks=[];let size=0;`

- L44 `try{`

- L46 `const {done,value}=await reader.read();if(done)break;`

- L48 `if(size>MAX_HTML_BYTES){await reader.cancel();throw failure('browserless_response_too_large');}`

- L52 `return Buffer.concat(chunks).toString('utf8');`

- L55 `export async function renderWithBrowserless(target,{endpoint=process.env.BROWSERLESS_URL,`

- L56 `token=process.env.BROWSERLESS_TOKEN,fetchImpl=fetch,timeoutMs=15000}={}){`

- L57 `const base=validEndpoint(endpoint);`

- L58 `if(!base||!String(token||'').trim())throw failure('browserless_not_configured');`

- L60 `try{page=new URL(target);}catch{throw failure('browserless_untrusted_result');}`

- L61 `if(page.protocol!=='https:'||page.username||page.password)throw failure('browserless_untrusted_result');`

- L62 `const api=new URL('/content',base);`

- L64 `try{`

- L66 `authorization:`Bearer ${String(token).trim()}`,`

- L68 `accept:'text/html',`

- L71 `if(!response.ok)throw failure('browserless_failed');`

- L72 `const siteStatus=Number(response.headers.get('x-response-code')||200);`

- L73 `if(!Number.isInteger(siteStatus)||siteStatus<200||siteStatus>=300)throw failure('browserless_failed');`

- L74 `if(!samePublicTarget(page.href,response.headers.get('x-response-url'),response.headers.get('x-response-ip')))`

- L76 `return {html:await limitedText(response),finalUrl:response.headers.get('x-response-url')||page.href};`

- L79 `export const BROWSERLESS_LIMITS=Object.freeze({timeoutMs:15000,maxHtmlBytes:MAX_HTML_BYTES,waitForTimeout:1500});`

#### `modules/iqs_search/budget.mjs`

108 行。以下是机械定位项，未命中不代表不存在。

- L7 `const LIMITS = { search: 2, fetch: 4 };`

- L9 `const hash = value => createHash('sha256').update(value).digest('hex');`

- L11 `function normalizeQuery(value) {`

- L12 `return String(value).trim().replace(/\s+/g, ' ').toLowerCase();`

- L15 `function normalizeUrl(value) {`

- L16 `try {`

- L17 `const url = new URL(String(value));`

- L18 `if (!/^https?:$/.test(url.protocol)) return null;`

- L20 `return url.toString();`

- L22 `return null;`

- L26 `function validScope(scope) {`

- L27 `return Boolean(scope) && ['actor', 'task', 'company'].every(`

- L31 `export function qualityLimits() {`

- L32 `const setting=(key,fallback,max)=>{`

- L33 `const value=Number(process.env[key]||fallback);`

- L34 `if(!Number.isInteger(value)||value<1||value>max)throw Error('invalid_research_budget_configuration');`

- L35 `return value;`

- L37 `return {search:setting('UTIDE_RESEARCH_SEARCH_LIMIT',6,12),fetch:setting('UTIDE_RESEARCH_PAGE_LIMIT',12,24),`

- L38 `render:setting('UTIDE_RESEARCH_RENDER_LIMIT',4,8)};`

- L42 `if (!validScope(scope)) return { success: false, error: 'trusted_task_scope_required' };`

- L43 `if (typeof key !== 'string' || !key.trim() || key.length > 4000) return { success: false, error: 'invalid_budget_key' };`

- L44 `const limit = limits[kind];`

- L45 `if (!limit) return { success: false, error: 'unknown_budget_kind' };`

- L47 `const file = path.join(directory, hash(kind + '\n' + scopeKey(scope)) + '.json');`

- L48 `const lock = file + '.lock';`

- L50 `try { handle = await fs.open(lock, 'wx', 0o600); }`

- L51 `catch (error) {`

- L52 `if (error.code === 'EEXIST') return { success: false, error: 'budget_busy_do_not_repeat' };`

- L55 `try {`

- L57 `try { state = JSON.parse(await fs.readFile(file, 'utf8')); }`

- L58 `catch (error) { if (error.code !== 'ENOENT') throw new Error('budget_state_unreadable'); }`

- L59 `if (!Number.isInteger(state.used) || state.used < 0 || !state.entries || typeof state.entries !== 'object') {`

- L62 `if (Object.hasOwn(state.entries, key)) return { ...state.entries[key], reused: true, used: state.used, limit };`

- L63 `if (state.used >= limit) {`

- L64 `return { success: false, error: `${kind}_budget_exhausted`, used: state.used, limit, hint: 'do_not_change_task_or_company_to_reset' };`

- L67 `const temp = file + '.' + randomUUID() + '.tmp';`

- L68 `await fs.writeFile(temp, JSON.stringify(state), { mode: 0o600, flag: 'wx' });`

- L75 `try { result = await run(state.used); }`

- L76 `catch (error) {`

- L78 `const category = error && ['timeout', 'search_failed', 'fetch_failed'].includes(error.code) ? error.code : `${kind}_failed_do_not_repeat`;`

- L83 `return { ...result, reused: false, used: state.used, limit };`

- L90 `export async function budgetedSearch({ directory, scope, query, run, cacheVersion = 'overseas-v2', limits=LIMITS }) {`

- L91 `const normalized = normalizeQuery(query);`

- L92 `const key = `${cacheVersion}\n${normalized}`;`

- L93 `if (!normalized) return { success: false, error: 'invalid_query' };`

- L94 `return withBudget({ directory, scope, kind: 'search', key, run: attempt => run(query, attempt),limits });`

- L97 `export async function budgetedFetch({ directory, scope, url, run, cacheVersion = 'page-fetch-v1', limits=LIMITS }) {`

- L98 `const normalized = normalizeUrl(url);`

- L99 `if (!normalized) return { success: false, error: 'invalid_url' };`

- L100 `return withBudget({ directory, scope, kind: 'fetch', key: `${cacheVersion}\n${normalized}`, run: () => run(normalized),limits });`

- L103 `export async function budgetedRender({directory,scope,url,run,limits=qualityLimits()}) {`

- L104 `return withBudget({directory,scope,kind:'render',key:`quality-v1\n${url}`,limits,`

- L105 `run:async()=>({success:true,...await run(url)})});`

- L108 `export const BUDGET_LIMITS = LIMITS;`

#### `modules/iqs_search/evidence.mjs`

197 行。以下是机械定位项，未命中不代表不存在。

- L3 约束候选原文：`// silently dropping everything after a fixed character budget. Every snippet keeps its`

- L6 `const MAX_TEXT = 200000;`

- L7 `const MAX_SNIPPET = 180;`

- L8 `const MAX_CONTACTS_PER_RESULT = 4;`

- L9 `const MAX_FACTS_PER_RESULT = 3;`

- L10 `const MAX_EMAILS = 6;`

- L11 `const MAX_PHONES = 4;`

- L12 `const MAX_PERSONS = 3;`

- L13 `const MAX_TOTAL_CONTACTS = 12;`

- L14 `const MAX_TOTAL_FACTS = 10;`

- L15 `const MAX_TOTAL_EVIDENCE_CHARS = 6000;`

- L17 `const EMAIL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+/g;`

- L18 `const PHONE_RE = /(?:(?:\+|00)\d{1,3}[\s.\-]?)?(?:\(?\d{2,4}\)?[\s.\-]?){2,5}\d{2,4}/g;`

- L19 `const PERSON_HINT_RE = /(CEO|CTO|COO|CFO|CMO|President|Vice President|VP\b|Director|Manager|Head of|Founder|Co-?founder|Owner|Sales|Marketing|Procurement|Purchasing|Business Development|Technical|Engineer|Chemist|销售|市场|采购|技术|工程|经理|总监|负责人|总经理|董事长|创始人|主管)/i;`

- L20 `const PERSON_HINT_GRE = new RegExp(PERSON_HINT_RE.source, 'gi');`

- L21 `const BUSINESS_HINT_RE = /(peptide|peptides|\bAPI\b|CDMO|CMO|GMP|manufactur|supplier|distribut|biotech|pharmaceut|cosmetic|nutraceut|logistics|software|technology|consulting|retail|financial|specializ|headquarter|founded|our (?:products|services)|原料|多肽|肽|生产|供应|出口|厂家|研发|定制|合成|代理|软件|物流|零售|主营|成立于|专注于)/i;`

- L22 `const NOISE_EMAIL_RE = /(example\.(com|org|net)|domain\.(com|net)|email\.com|sentry|wixpress|godaddy|squarespace|cloudflare|@2x|@3x)/i;`

- L23 `const NAME_RE = /\b([A-Z][a-z]{1,20}(?: [A-Z][a-z]{1,20}){1,2})\b/;`

- L24 `const SENTENCE_SPLIT_RE = /[。！？!?；;\n]|(?<=\.)\s+(?=[A-Z])/;`

- L26 `function normalize(text) {`

- L27 `return String(text || '').replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();`

- L30 `function window(text, index, radius = MAX_SNIPPET) {`

- L31 `const start = Math.max(0, index - radius);`

- L32 `const end = Math.min(text.length, index + radius);`

- L33 `return { snippet: text.slice(start, end), offset: start, truncated: start > 0 || end < text.length };`

- L36 `function digitsOf(value) {`

- L37 `return (value.match(/\d/g) || []).length;`

- L40 `function plausiblePhone(value) {`

- L41 `const digits = digitsOf(value);`

- L42 `return digits >= 7 && digits <= 20;`

- L45 约束候选原文：`// Never invent a contact: every candidate must come from provider text.`

- L46 `function contactCandidates(text, limit) {`

- L47 `const out = [];`

- L48 `const seen = new Set();`

- L49 `const push = (kind, value, index) => {`

- L50 `const clean = kind === 'email' ? value.toLowerCase() : value.replace(/\s+/g, ' ').trim();`

- L51 `if (!clean || seen.has(kind + clean) || out.length >= limit) return;`

- L57 `const emailMatches=[];`

- L59 `const start=Math.max(0,at-64),end=Math.min(text.length,at+255);`

- L61 `const index=start+match.index;`

- L62 `if(index>0 && /[A-Za-z0-9._%+-]/.test(text[index-1]))continue;`

- L63 `const after=index+match[0].length;`

- L64 `if(after<text.length && (/[A-Za-z0-9-]/.test(text[after])`

- L70 `if (NOISE_EMAIL_RE.test(match[0])) continue;`

- L74 `if (!plausiblePhone(match[0])) continue;`

- L77 `return out;`

- L80 `function personCandidates(text, limit) {`

- L81 `const out = [];`

- L82 `const seen = new Set();`

- L85 `if (out.length >= limit) break;`

- L86 `const around = text.slice(Math.max(0, match.index - 80), match.index + 120);`

- L87 `const name = around.match(NAME_RE);`

- L88 `const role = match[0];`

- L89 `const key = (name ? name[1] : '') + role;`

- L90 `if (seen.has(key)) continue;`

- L92 `const point = text.indexOf(role, Math.max(0, match.index));`

- L94 `kind: 'person',`

- L95 `value: name ? `${name[1]}（${role}）` : role,`

- L96 `guessed_name: !name,`

- L100 `return out;`

- L103 `function businessFacts(text, limit) {`

- L104 `const out = [];`

- L105 `const seen = new Set();`

- L108 `if (out.length >= limit || consumed > MAX_TEXT) break;`

- L109 `const trimmed = sentence.trim();`

- L110 `if(/cookie policy|privacy policy|terms of use|all rights reserved/i.test(trimmed))continue;`

- L111 `if (trimmed.length < 12 || !BUSINESS_HINT_RE.test(trimmed)) continue;`

- L112 `const matched = [...new Set((trimmed.match(BUSINESS_HINT_RE) || []).map(x => x.toLowerCase()))].slice(0, 4);`

- L113 `const key = trimmed.slice(0, 60).toLowerCase();`

- L114 `if (seen.has(key)) continue;`

- L118 `kind: 'business',`

- L119 `snippet: trimmed.length > MAX_SNIPPET * 2 ? trimmed.slice(0, MAX_SNIPPET * 2) : trimmed,`

- L120 `truncated: trimmed.length > MAX_SNIPPET * 2,`

- L124 `return out;`

- L127 `export function extractEvidence({ title = '', url = '', mainText = '' } = {}) {`

- L128 `const text = normalize(mainText).slice(0, MAX_TEXT);`

- L129 `const contacts = [`

- L133 `const facts = businessFacts(text, MAX_FACTS_PER_RESULT);`

- L134 `const hasDirectContact = contacts.some(c => c.kind === 'email' || c.kind === 'phone');`

- L135 `return {`

- L137 `title: String(title).slice(0, 200),`

- L138 `text_scanned: text.length,`

- L139 `text_truncated: normalize(mainText).length > MAX_TEXT,`

- L140 `contacts: contacts.map(c => ({ ...c, source: url })),`

- L141 `facts: facts.map(f => ({ ...f, source: url })),`

- L142 `evidence_status: hasDirectContact ? 'contact_found' : (contacts.length || facts.length ? 'partial' : 'none'),`

- L146 约束候选原文：`// Bounded, source-preserving merge for ONE company. Callers must pass one company only;`

- L148 `export function mergeEvidence(items, company = '') {`

- L150 `const facts = [];`

- L151 `const seenContact = new Set();`

- L152 `const seenFact = new Set();`

- L156 `const key = contact.kind + contact.value;`

- L157 `if (seenContact.has(key) || contacts.length >= MAX_TOTAL_CONTACTS) continue;`

- L158 `const size = contact.snippet.length;`

- L159 `if (chars + size > MAX_TOTAL_EVIDENCE_CHARS) continue;`

- L165 `const key = fact.snippet.slice(0, 60).toLowerCase();`

- L166 `if (seenFact.has(key) || facts.length >= MAX_TOTAL_FACTS) continue;`

- L167 `const size = fact.snippet.length;`

- L168 `if (chars + size > MAX_TOTAL_EVIDENCE_CHARS) continue;`

- L174 `const emails = contacts.filter(c => c.kind === 'email').map(c => c.value);`

- L175 `const phones = contacts.filter(c => c.kind === 'phone').map(c => c.value);`

- L176 `const people = contacts.filter(c => c.kind === 'person').map(c => c.value);`

- L177 `const status = emails.length || phones.length ? 'contact_found'`

- L179 `return {`

- L183 `sources: [...new Set((items || []).map(i => i.url).filter(Boolean))].slice(0, 8),`

- L184 `verified: {`

- L185 `emails: [...new Set(emails)],`

- L186 `phones: [...new Set(phones)],`

- L187 `people: [...new Set(people)],`

- L189 `missing: [`

- L193 `evidence_status: status,`

- L194 `verification: 'public_source_extract_not_deliverability_verified',`

- L195 `note: '证据片段来自公开检索结果并保留各自来源；未出现的内容不得推测或补全。',`

#### `modules/iqs_search/fetch.mjs`

162 行。以下是机械定位项，未命中不代表不存在。

- L11 `const MAX_TEXT = 200000;`

- L13 `function htmlToText(html) {`

- L14 `return String(html)`

- L25 `const reader = response.body.getReader();`

- L26 `const chunks = [];`

- L28 `try {`

- L30 `const { done, value } = await reader.read();`

- L31 `if (done) break;`

- L33 `if (bytes > 2 * 1024 * 1024) { await reader.cancel(); throw Object.assign(new Error('response_too_large'), { code: 'fetch_failed' }); }`

- L37 `return Buffer.concat(chunks).toString('utf8');`

- L40 `function pageEvidence(url,body){`

- L41 `const title=(body.match(/<title[^>]*>([\s\S]{0,200}?)<\/title>/i)||[])[1]||'';`

- L42 `const text=htmlToText(body).slice(0,MAX_TEXT);`

- L43 `return extractEvidence({url,title,mainText:text});`

- L46 `function researchContent(url,body){`

- L47 `const links=[];const seen=new Set();`

- L49 `try{`

- L50 `const target=new URL(match[1].replace(/&amp;/g,'&'),url);target.hash='';`

- L51 `if(!['http:','https:'].includes(target.protocol)||target.username||target.password||seen.has(target.href))continue;`

- L58 `const text=htmlToText(body);`

- L60 `const windows=[text.slice(0,4000)];`

- L62 `if(windows.join(' ').length>=11000)break;`

- L65 `return {research_text:windows.join(' … ').slice(0,12000),links:links.slice(0,40)};`

- L68 `function mergePageEvidence(primary,rendered){`

- L69 `const contacts=[];const seenContacts=new Set();`

- L71 `const key=`${item.kind}:${item.value}`;`

- L72 `if(seenContacts.has(key)||contacts.length>=4)continue;`

- L75 `const facts=[];const seenFacts=new Set();`

- L77 `const key=String(item.snippet||'').slice(0,60).toLowerCase();`

- L78 `if(seenFacts.has(key)||facts.length>=3)continue;`

- L81 `const hasDirect=contacts.some(c=>['email','phone'].includes(c.kind));`

- L82 `return {...primary,title:primary.title||rendered.title,contacts,facts,`

- L83 `evidence_status:hasDirect?'contact_found':contacts.length||facts.length?'partial':'none'};`

- L86 `function needsRender(url,evidence,text,html,researchMode=false){`

- L87 `if(!researchMode&&evidence.contacts.some(c=>['email','phone'].includes(c.kind)))return false;`

- L89 `return text.length<500`

- L95 `export async function fetchPage(url,{staticFetch=publicFetch,render=renderWithBrowserless,`

- L96 `browserlessEnabled=Boolean(process.env.BROWSERLESS_URL&&process.env.BROWSERLESS_TOKEN),researchMode=false}={}) {`

- L97 `const response = await staticFetch(url);`

- L98 `if(!response.ok){`

- L99 `if(!browserlessEnabled||![401,403,406].includes(response.status))`

- L102 `const rendered=await render(response.url||url);`

- L103 `const evidence=pageEvidence(rendered.finalUrl,rendered.html);`

- L104 `return {success:Boolean(evidence.contacts.length||evidence.facts.length||researchMode),kind:'page_fetch',...evidence,`

- L108 `const type = (response.headers.get('content-type') || '').toLowerCase();`

- L109 `if (type && !/text\/html|text\/plain|application\/json/.test(type)) {`

- L112 `const body = await readLimited(response);`

- L113 `const finalUrl=response.url||url;`

- L114 `const text=htmlToText(body).slice(0,MAX_TEXT);`

- L115 `const evidence=pageEvidence(finalUrl,body);`

- L117 `if(browserlessEnabled&&needsRender(finalUrl,evidence,text,body,researchMode)){`

- L118 `try{`

- L119 `const rendered=await render(finalUrl);`

- L120 `const renderedEvidence=pageEvidence(rendered.finalUrl,rendered.html);`

- L121 `const merged=mergePageEvidence(evidence,renderedEvidence);`

- L122 `const extra=researchMode?researchContent(rendered.finalUrl,rendered.html):{};`

- L123 `if(researchMode){`

- L124 `const original=researchContent(finalUrl,body);`

- L128 `return {success:Boolean(merged.contacts.length||merged.facts.length||researchMode),kind:'page_fetch',...merged,...extra,`

- L133 `if(!evidence.contacts.length&&!evidence.facts.length&&!(researchMode&&text))throw Object.assign(new Error('browserless_fallback_failed'),{code:'fetch_failed'});`

- L136 `return { success: Boolean(evidence.contacts.length || evidence.facts.length || researchMode&&text), kind: 'page_fetch', ...evidence,`

- L140 `if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {`

- L141 `const url = process.argv[2];`

- L142 `const resolved = resolveTaskScope();`

- L143 `if (!resolved.ok || !url) {`

- L147 `try {`

- L148 `const result = await budgetedFetch({`

- L149 `directory: actorDirectory(process.env.UTIDE_IQS_BUDGET_DIR || path.join(process.cwd(), '.utide-iqs-budget'), resolved.scope),`

- L150 `scope: resolved.scope, url, run: fetchPage, cacheVersion:'page-fetch-browserless-v1',`

- L153 `if (!result.success) process.exitCode = 1;`

- L155 `const code = error && ['TimeoutError', 'AbortError'].includes(error.name) ? 'timeout' : 'fetch_failed';`

- L162 `export { verifyTaskScope };`

#### 本批文件里我没把握的地方
本批为机械定位，实际调用关系、隐式分支及部署加载情况需另行核验。

### 补充第 6 批（10 个）

#### `modules/iqs_search/public-fetch.mjs`

53 行。以下是机械定位项，未命中不代表不存在。

- L8 `export function publicAddress(address) {`

- L9 `if(net.isIP(address)===4) {`

- L10 `const [a,b]=address.split('.').map(Number);`

- L11 `return !(a===0 || a===10 || a===127 || a>=224 || a===169&&b===254`

- L16 `return net.isIP(address)===6 && /^[23][0-9a-f]{3}:/i.test(address)`

- L20 `export function publicFetch(value,{lookup=dns.lookup,redirects=3,deadline=Date.now()+20000}={}) {`

- L21 `return new Promise((resolve,reject)=>{`

- L22 `let url;try{url=new URL(value);}catch{return reject(Error('invalid_url'));}`

- L23 `if(!['http:','https:'].includes(url.protocol) || url.username || url.password`

- L24 `|| url.port && !['80','443'].includes(url.port))return reject(Error('invalid_url'));`

- L25 `if(deadline<=Date.now())return reject(Error('fetch_timeout'));`

- L26 `const hostname=url.hostname.replace(/^\[|\]$/g,'');`

- L27 `if(net.isIP(hostname) && !publicAddress(hostname))return reject(Error('non_public_address'));`

- L28 `const request=(url.protocol==='https:'?https:http).get(url,{`

- L29 `signal:AbortSignal.timeout(Math.max(1,deadline-Date.now())),agent:false,`

- L30 `headers:{accept:'text/html,text/plain','user-agent':'utide-research/1.0'},`

- L31 `lookup:(host,options,callback)=>lookup(host,{all:true},(err,addresses)=>{`

- L32 `if(err)return callback(err);`

- L33 `if(!addresses.length || addresses.some(x=>!publicAddress(x.address)))return callback(Error('non_public_address'));`

- L34 `return options.all?callback(null,addresses):callback(null,addresses[0].address,addresses[0].family);`

- L37 `if(response.statusCode>=300 && response.statusCode<400){`

- L39 `if(!response.headers.location || redirects<=0)return reject(Error('redirect_limit'));`

- L40 `let next;try{next=new URL(response.headers.location,url);}catch{return reject(Error('invalid_redirect'));}`

- L41 `if(url.protocol==='https:' && next.protocol!=='https:')return reject(Error('insecure_redirect'));`

- L42 `publicFetch(next,{lookup,redirects:redirects-1,deadline}).then(resolve,reject);return;`

- L44 `const headers=new Headers();`

- L46 `try {`

- L47 `const result=new Response([204,205].includes(response.statusCode)?null:Readable.toWeb(response),{status:response.statusCode,headers});`

#### `modules/iqs_search/runner.mjs`

150 行。以下是机械定位项，未命中不代表不存在。

- L14 `const FETCH_CACHE_VERSION='page-fetch-browserless-v1';`

- L16 `function officialUrl(value){`

- L17 `if(!value)return '';`

- L18 `try{const url=new URL(/^https?:\/\//i.test(value)?value:`https://${value}`);`

- L19 `return /^https?:$/.test(url.protocol)&&!url.username&&!url.password?url.href:'';`

- L20 `}catch{return '';}`

- L23 `export async function storedEvidence(directory,scope,company=scope.company,website='') {`

- L24 `const items=[];const eligibleHosts=new Set();`

- L25 `const provided=officialUrl(website);if(provided)eligibleHosts.add(new URL(provided).hostname);`

- L27 `const digest=createHash('sha256').update(kind+'\n'+scopeKey(scope)).digest('hex');`

- L29 `try {state=JSON.parse(await fs.readFile(path.join(directory,digest+'.json'),'utf8'));}`

- L30 `catch(e){if(e.code==='ENOENT')continue;throw e;}`

- L32 `if(result.success && Array.isArray(result.data?.web)`

- L36 `else if(result.success && (result.evidence || result.kind==='page_fetch')) {`

- L37 `const ev=result.evidence || result;`

- L39 `if(host&&eligibleHosts.has(host))items.push({url:ev.url,contacts:ev.contacts||[],facts:ev.facts||[]});`

- L43 `return mergeEvidence(items,company);`

- L46 `export async function runResearch(input,{searchFn=search,fetchFn=fetchPage}={}) {`

- L47 `const {scope,operation,query,url}=input;`

- L48 `if(!scope || !['actor','task','company'].every(k=>typeof scope[k]==='string' && scope[k] && scope[k].length<=1000))`

- L49 `return {success:false,error:'invalid_scope'};`

- L50 `const directory=actorDirectory(input.directory,scope);`

- L51 `const companyName=String(input.company_name||scope.company).trim().slice(0,255);`

- L52 `if(operation==='quality_search'){`

- L53 `const result=await budgetedSearch({directory,scope,query,cacheVersion:'quality-v1',limits:qualityLimits(),`

- L54 `run:(q,attempt)=>searchFn(q,companyName,attempt===1?'GlobalBasic':'GlobalAdvanced',input.website||'',true)});`

- L55 `const documents=(result.data?.web||[]).map(x=>({url:x.url,title:x.title||'',text:x.research_text||x.description||'',links:[]}));`

- L56 `return {success:Boolean(result.success),error:result.error,used:result.used,limit:result.limit,reused:result.reused,documents};`

- L58 `if(operation==='quality_fetch'){`

- L59 `const allowed=new Set();const provided=officialUrl(input.website);if(provided)allowed.add(provided);`

- L61 `const digest=createHash('sha256').update(kind+'\n'+scopeKey(scope)).digest('hex');`

- L63 `catch(e){if(e.code==='ENOENT')continue;throw e;}`

- L65 `if(!key.startsWith('quality-v1\n')||!value.success)continue;`

- L67 `if(value.url)allowed.add(value.url);`

- L71 `if(!allowed.has(url))return {success:false,error:'url_not_from_current_research',documents:[]};`

- L72 `const limits=qualityLimits();`

- L73 `const result=await budgetedFetch({directory,scope,url,cacheVersion:'quality-v1',limits,`

- L74 `run:target=>fetchFn(target,{researchMode:true,render:async page=>{`

- L75 `const rendered=await budgetedRender({directory,scope,url:page,limits,run:renderWithBrowserless});`

- L76 `if(!rendered.success)throw Error('render_unavailable');`

- L77 `return rendered;`

- L79 `return {success:Boolean(result.success),error:result.error,used:result.used,limit:result.limit,reused:result.reused,`

- L80 `render_status:result.render_status,`

- L81 `documents:result.success?[{url:result.url||url,title:result.title||'',text:result.research_text||'',links:result.links||[]}]:[]};`

- L83 `if(operation==='summary')return {success:true,evidence:await storedEvidence(directory,scope,companyName,input.website)};`

- L84 `if(operation==='search')return budgetedSearch({directory,scope,query,`

- L85 `run:(q,attempt)=>searchFn(q,companyName,attempt===1?'GlobalBasic':'GlobalAdvanced',input.website||'')});`

- L86 `if(operation==='fetch') {`

- L87 `const evidence=await storedEvidence(directory,scope);`

- L89 `const hosts=new Set(evidence.sources.map(s=>new URL(s).hostname));`

- L90 `let parsed;try{parsed=new URL(url);}catch{return {success:false,error:'invalid_url'};}`

- L91 `if(!hosts.has(parsed.hostname) || parsed.username || parsed.password)`

- L92 `return {success:false,error:'url_not_from_current_research'};`

- L93 `return budgetedFetch({directory,scope,url,run:fetchFn,cacheVersion:FETCH_CACHE_VERSION});`

- L95 `if(operation==='batch_research') {`

- L96 `if(!companyName)return {success:false,error:'company_name_required'};`

- L97 `const fetched=[];const provided=officialUrl(input.website);`

- L98 `if(provided){`

- L99 `const result=await budgetedFetch({directory,scope,url:provided,run:fetchFn,cacheVersion:FETCH_CACHE_VERSION});`

- L101 `const evidence=await storedEvidence(directory,scope,companyName,provided);`

- L102 `if(evidence.facts.length && evidence.contacts.some(c=>['email','phone'].includes(c.kind)))`

- L103 `return {success:true,evidence,searches:[],fetches:fetched,engine_types:[]};`

- L106 约束候选原文：`// Earlier searches may consume budget, but must not silently turn round one into Advanced.`

- L107 `const searchOnce=(q,engineType)=>budgetedSearch({directory,scope,query:q,cacheVersion:'overseas-v2',`

- L108 `run:text=>searchFn(text,companyName,engineType,input.website||'')});`

- L109 `const first=await searchOnce([companyName,'official website company background'].join(' '),'GlobalBasic');`

- L110 `const firstWeb=Array.isArray(first.data?.web)?first.data.web:[];`

- L111 `const firstEvidence=await storedEvidence(directory,scope,companyName,provided);`

- L112 `const hasContact=firstEvidence.contacts.some(c=>['email','phone'].includes(c.kind));`

- L113 `const hasFacts=firstEvidence.facts.length>0;`

- L114 `const searches=[{engineType:first.engineType||'GlobalBasic',success:Boolean(first.success),used:first.used,limit:first.limit}];`

- L116 `if(!first.success||!hasContact||!hasFacts) {`

- L117 `const domains=firstWeb.map(item=>{try{return new URL(item.url).hostname.replace(/^www\./,'');}catch{return '';}}).filter(Boolean);`

- L118 `const titles=firstWeb.map(item=>String(item.title||'').replace(/[^\p{L}\p{N} .&-]/gu,' ').trim()).filter(Boolean);`

- L119 `const anchors=[...new Set([...domains.slice(0,2),...titles.slice(0,1)])].join(' ');`

- L120 `const secondQuery=[companyName,anchors||provided,'contact email phone company'].filter(Boolean).join(' ').slice(0,1000);`

- L124 `const allResults=[...firstWeb,...(second?.data?.web||[])];`

- L125 `const sources=[...new Set([...allResults.map(x=>x.url),...firstEvidence.sources].filter(Boolean))];`

- L127 `const score=value=>/contact|about|team|product|service|portfolio|quality/i.test(new URL(value).pathname)?0:1;`

- L128 `return score(a)-score(b);`

- L130 `const selected=new Set(fetched.map(item=>item.url));`

- L132 `const result=await budgetedFetch({directory,scope,url:pageUrl,run:fetchFn,cacheVersion:FETCH_CACHE_VERSION});`

- L135 `const evidence=await storedEvidence(directory,scope,companyName,provided);`

- L136 `const candidates=[first,second].filter(Boolean).flatMap(r=>r.candidates||[]).slice(0,3);`

- L137 `return {success:sources.length>0,evidence,searches,fetches:fetched,`

- L138 `engine_types:searches.map(s=>s.engineType),`

- L141 `return {success:false,error:'invalid_operation'};`

- L144 `if(process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href===import.meta.url) {`

- L145 `try {`

- L147 `const input=JSON.parse(raw);`

#### `modules/iqs_search/search.mjs`

113 行。以下是机械定位项，未命中不代表不存在。

- L9 `const plainText=value=>typeof value==='string'?value.replace(/<[^>]*>/g,' ').replace(/\s+/g,' ').trim():'';`

- L10 `const entityKey=value=>String(value||'').normalize('NFKC').toLocaleLowerCase().replace(/[^\p{L}\p{N}]/gu,'');`

- L12 `function matchStatus(item,company,officialWebsite,text) {`

- L15 `if(expected && (host===expected || host.endsWith('.'+expected)))return 'exact';`

- L16 `const key=entityKey(company);`

- L17 `if(!key)return typeof item.rerankScore==='number'&&item.rerankScore<=0.5?'unmatched':'exact';`

- L18 `const title=entityKey(item.title),url=entityKey(item.link),body=entityKey(text);`

- L19 `if(title.includes(key)||url.includes(key)||body.includes(key))return 'exact';`

- L21 `if(key.length>=7 && [title,url,body].some(value=>value.includes(key.slice(0,Math.min(8,key.length)))))return 'possible';`

- L22 `return 'unmatched';`

- L25 `export function compactResults(data, company = '', {officialWebsite='',researchText=false} = {}) {`

- L26 `const exact=[];const candidates=[];const seen=new Set();`

- L28 `if (typeof item.link !== 'string' || item.link.length > 2000 || !/^https?:\/\//i.test(item.link) || seen.has(item.link)) continue;`

- L30 `const main=plainText(item.mainText),text=main||plainText(item.snippet||item.summary||item.description);`

- L31 `const status=matchStatus(item,company,officialWebsite,text);`

- L32 `if(status==='unmatched')continue;`

- L33 `const evidence = extractEvidence({ title: item.title, url: item.link, mainText: text });`

- L34 `const output={`

- L35 `title: String(item.title || '').slice(0, 200),url: item.link,`

- L36 `description: text.slice(0, 800),description_truncated: text.length > 800,`

- L37 `score: typeof item.rerankScore==='number'?item.rerankScore:null,`

- L38 `match_status:status,evidence_status:evidence.evidence_status,contacts:evidence.contacts,facts:evidence.facts,`

- L43 `const byQuality=(a,b)=>(a.match_status==='exact'?0:1)-(b.match_status==='exact'?0:1)`

- L46 `const items=exact.slice(0,researchText?8:4).map((item,index)=>({...item,position:index+1}));`

- L47 `const possible=candidates.slice(0,2).map(({title,url,score})=>({title,url,score,match_status:'possible'}));`

- L48 `return {`

- L49 `success: items.length > 0,`

- L50 `data: { web: items },`

- L53 `evidence: mergeEvidence(items, company),`

- L54 `evidence_note: 'description 仅为体积受限概览；联系方式与业务证据以 evidence（含各自 source）为准，截断不代表已阅读全文。',`

- L55 `limits: { max_results: 4, max_description_chars: 800, max_evidence_chars: 6000 },`

- L59 `function getApiKey() {`

- L60 `if (process.env.ALI_IQS_API_KEY) return process.env.ALI_IQS_API_KEY;`

- L61 `const file = path.join(process.cwd(), '.env');`

- L62 `if (fs.existsSync(file)) {`

- L63 `const match = fs.readFileSync(file, 'utf8').match(/^\s*ALI_IQS_API_KEY\s*=\s*(.+)\s*$/m);`

- L64 `if (match) return match[1].trim().replace(/^(['"])(.*)\1$/, '$2');`

- L69 `export async function search(query, company = '', engineType = 'GlobalBasic', officialWebsite = '', researchText=false) {`

- L70 `if(!['GlobalBasic','GlobalAdvanced','Generic'].includes(engineType))throw Object.assign(new Error('invalid_engine'),{code:'search_failed'});`

- L71 `const response = await fetch('https://cloud-iqs.aliyuncs.com/search/unified', {`

- L72 `method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${getApiKey()}` },`

- L73 `body: JSON.stringify({ query, engineType, contents: { mainText: true, markdownText: false, summary: false } }),`

- L74 `signal: AbortSignal.timeout(20000), redirect: 'error' });`

- L75 `if (!response.ok) throw Object.assign(new Error(`http_${response.status}`), { code: 'search_failed' });`

- L76 约束候选原文：`// Limit provider response before parsing; never emit raw bodies or error responses.`

- L77 `const reader = response.body.getReader(); const chunks = []; let bytes = 0;`

- L78 `try {`

- L80 `const { done, value } = await reader.read(); if (done) break;`

- L82 `if (bytes > 2 * 1024 * 1024) { await reader.cancel(); throw Object.assign(new Error('response_too_large'), { code: 'search_failed' }); }`

- L86 `return { ...compactResults(JSON.parse(Buffer.concat(chunks).toString('utf8')), company, {officialWebsite,researchText}), engineType };`

- L89 `if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {`

- L90 `const query = process.argv[2];`

- L91 `const resolved = resolveTaskScope();`

- L92 `if (!query || query.length > 1000) {`

- L97 `hint: '任务与公司由可信运行器签发的 UTIDE_IQS_TASK_TOKEN 决定，模型参数不能重置预算。' }));`

- L100 `try {`

- L101 `const result = await budgetedSearch({`

- L102 `directory: actorDirectory(process.env.UTIDE_IQS_BUDGET_DIR || path.join(process.cwd(), '.utide-iqs-budget'), resolved.scope),`

- L103 `scope: resolved.scope, query, run: (q,attempt) => search(q, resolved.scope.company.split(':').slice(1).join(':')||resolved.scope.company,attempt===1?'GlobalBasic':'GlobalAdvanced'),`

- L106 `if (!result.success) process.exitCode = 1;`

- L108 `const category = /^http_\d+$|^missing_api_key$|^response_too_large$/.test(error.message) ? error.message`

#### `modules/iqs_search/task-scope.mjs`

91 行。以下是机械定位项，未命中不代表不存在。

- L4 约束候选原文：`// must not reset a company budget.`

- L10 `const CONTEXT = 'utide-iqs-task-v1';`

- L11 `const MAX_TTL_MS = 12 * 60 * 60 * 1000;`

- L13 `function encode(value) {`

- L14 `return Buffer.from(JSON.stringify(value), 'utf8').toString('base64url');`

- L17 `function decode(value) {`

- L18 `return JSON.parse(Buffer.from(String(value), 'base64url').toString('utf8'));`

- L21 `function signature(key, payload) {`

- L22 `return createHmac('sha256', key).update(`${CONTEXT}\n${payload}`).digest('base64url');`

- L25 `export function issueTaskScope({ key, actor, task, company, now = Date.now(), ttlMs = 6 * 60 * 60 * 1000 } = {}) {`

- L27 `if (typeof value !== 'string' || !value.trim() || value.length > 1000) {`

- L31 `const ttl = Math.min(Number(ttlMs) > 0 ? Number(ttlMs) : 0, MAX_TTL_MS);`

- L32 `if (!ttl) throw new Error('invalid_task_scope_input');`

- L33 `const payload = encode({ v: 1, actor, task, company, iat: now, exp: now + ttl });`

- L34 `return `v1.${payload}.${signature(key, payload)}`;`

- L37 `export function verifyTaskScope(token, { key, now = Date.now() } = {}) {`

- L38 `if (typeof token !== 'string' || !token.startsWith('v1.') || token.length > 4096) return { ok: false, error: 'trusted_task_scope_required' };`

- L39 `if (typeof key !== 'string' || !key) return { ok: false, error: 'missing_task_key' };`

- L40 `const parts = token.split('.');`

- L41 `if (parts.length !== 3) return { ok: false, error: 'trusted_task_scope_required' };`

- L42 `const expected = Buffer.from(signature(key, parts[1]), 'utf8');`

- L43 `const provided = Buffer.from(parts[2], 'utf8');`

- L44 `if (expected.length !== provided.length || !timingSafeEqual(expected, provided)) {`

- L46 `return { ok: false, error: 'trusted_task_scope_invalid' };`

- L49 `try { claims = decode(parts[1]); } catch { return { ok: false, error: 'trusted_task_scope_invalid' }; }`

- L50 `if (!claims || claims.v !== 1 || !Number.isFinite(claims.exp) || claims.exp <= now) {`

- L51 `return { ok: false, error: 'trusted_task_scope_expired' };`

- L54 `if (typeof claims[field] !== 'string' || !claims[field].trim() || claims[field].length > 1000) {`

- L55 `return { ok: false, error: 'trusted_task_scope_invalid' };`

- L58 `return { ok: true, scope: { actor: claims.actor, task: claims.task, company: claims.company, expiresAt: claims.exp } };`

- L61 `function readKeyFile(file) {`

- L62 `try {`

- L63 `const stat = fs.statSync(file);`

- L64 `if (stat.mode & 0o077) throw new Error('task_key_file_permissions');`

- L66 `if (error.code === 'ENOENT') throw new Error('missing_task_key');`

- L69 `return fs.readFileSync(file, 'utf8').trim();`

- L72 约束候选原文：`// Key material must exist only in the trusted runner environment. A caller that can read`

- L74 `export function resolveTaskScope(env = process.env, now = Date.now()) {`

- L75 `const token = env.UTIDE_IQS_TASK_TOKEN;`

- L76 `if (typeof token !== 'string' || !token) return { ok: false, error: 'trusted_task_scope_required' };`

- L78 `const keyFile = env.UTIDE_IQS_TASK_KEY_FILE;`

- L79 `if ((!key || !key.trim()) && keyFile) key = readKeyFile(path.resolve(keyFile));`

- L80 `if (!key || !key.trim()) return { ok: false, error: 'missing_task_key' };`

- L81 `return verifyTaskScope(token, { key, now });`

- L84 `export function scopeKey(scope) {`

- L85 `return JSON.stringify([scope.actor, scope.task, scope.company]);`

- L89 `export function actorDirectory(directory, scope) {`

- L90 `return path.join(directory, createHash('sha256').update(scope.actor).digest('hex').slice(0, 32));`

#### `modules/wecom_entry/runtime/save-grant.mjs`

104 行。以下是机械定位项，未命中不代表不存在。

- L8 `const CONTEXT = 'utide-save-grant-v1';`

- L9 `const MAX_TTL_MS = 60 * 60 * 1000;`

- L10 `const TOKEN_RE = /^v1\.[A-Za-z0-9_-]{1,2048}\.[A-Za-z0-9_-]{20,200}$/;`

- L12 `const b64u = value => Buffer.from(JSON.stringify(value), 'utf8').toString('base64url');`

- L13 `const unb64u = value => JSON.parse(Buffer.from(String(value), 'base64url').toString('utf8'));`

- L15 `function sign(key, payload) {`

- L16 `return createHmac('sha256', key).update(`${CONTEXT}\n${payload}`).digest('base64url');`

- L19 `function checkText(value, max = 256) {`

- L20 `return typeof value === 'string' && value.trim() && value.length <= max;`

- L23 `export function issueSaveGrant({ key, actor, session, task, intent, now = Date.now(), ttlMs = MAX_TTL_MS, jti, scope } = {}) {`

- L24 `if (!checkText(key, 4096)) throw new Error('invalid_grant_key');`

- L25 `if (!checkText(actor, 128) || !checkText(session, 512) || !checkText(task, 512)) throw new Error('invalid_grant_scope');`

- L26 `if (!['save','no_save','send','batch_send','cleanup'].includes(intent)) throw new Error('invalid_grant_intent');`

- L27 `const ttl = Math.min(Number(ttlMs) > 0 ? Number(ttlMs) : MAX_TTL_MS, MAX_TTL_MS);`

- L28 `const payload = b64u({ v: 1, actor, session, task, intent, ...(scope?{scope}:{}), jti: jti || createHash('sha256').update(`${actor}|${session}|${task}|${now}|${Math.random()}`).digest('hex').slice(0, 32), iat: now, exp: now + ttl });`

- L29 `return `v1.${payload}.${sign(key, payload)}`;`

- L32 `export function verifySaveGrant(token, { key, actor, now = Date.now() } = {}) {`

- L33 `if (!checkText(key, 4096)) return { ok: false, error: 'missing_grant_key' };`

- L34 `if (typeof token !== 'string' || !TOKEN_RE.test(token)) return { ok: false, error: 'invalid_grant_format' };`

- L35 `const [, payload, provided] = token.split('.');`

- L36 `const expected = Buffer.from(sign(key, payload), 'utf8');`

- L37 `const got = Buffer.from(provided, 'utf8');`

- L38 `if (expected.length !== got.length || !timingSafeEqual(expected, got)) return { ok: false, error: 'invalid_grant_signature' };`

- L40 `try { claims = unb64u(payload); } catch { return { ok: false, error: 'invalid_grant_payload' }; }`

- L41 `if (!claims || claims.v !== 1 || !Number.isFinite(claims.exp) || claims.exp <= now) return { ok: false, error: 'grant_expired' };`

- L42 `if (!['save','no_save','send','batch_send','batch_review','cleanup'].includes(claims.intent)) return { ok: false, error: 'invalid_grant_intent' };`

- L43 `if (actor && claims.actor !== actor) return { ok: false, error: 'grant_actor_mismatch' };`

- L44 `if (!checkText(claims.actor, 128) || !checkText(claims.session, 512) || !checkText(claims.task, 512) || !checkText(claims.jti, 64)) {`

- L45 `return { ok: false, error: 'invalid_grant_scope' };`

- L47 `return { ok: true, grant: claims };`

- L50 约束候选原文：`// Grants are single-use: the plugin consumes the file after attaching it once.`

- L51 `export function grantFile(dir, actor, session) {`

- L52 `if (!session) throw new Error('grant_session_required');`

- L53 `return path.join(dir, createHash('sha256').update(JSON.stringify([actor,session])).digest('hex') + '.json');`

- L56 `export function writeGrant(dir, actor, token) {`

- L58 `const claims=unb64u(token.split('.')[1]);`

- L59 `const file = grantFile(dir, actor, claims.session);`

- L60 `const temp = `${file}.${process.pid}.${Date.now()}.tmp`;`

- L63 `return file;`

- L66 `export function consumeGrant(dir, actor, session) {`

- L67 `const file = grantFile(dir, actor, session);`

- L69 `try { raw = fs.readFileSync(file, 'utf8'); } catch { return null; }`

- L70 `try {`

- L71 `const parsed = JSON.parse(raw);`

- L72 `const token = typeof parsed?.token === 'string' ? parsed.token : null;`

- L73 `if (!token) return null;`

- L74 `const claims=unb64u(token.split('.')[1]);`

- L75 `if (claims.actor!==actor || claims.session!==session || claims.exp<=Date.now()) return null;`

- L76 约束候选原文：`// Only consume after the session matches; otherwise another session may still need it.`

- L77 `try { fs.unlinkSync(file); } catch {}`

- L78 `return token;`

- L79 `} catch { return null; }`

- L82 `export function clearGrant(dir,actor,session) {`

- L83 `try {fs.unlinkSync(grantFile(dir,actor,session));}`

- L84 `catch(e) {if(e.code!=='ENOENT')throw e;}`

- L87 `export function grantDirFromEnv(env = process.env) {`

- L88 `return env.UTIDE_SAVE_GRANT_DIR || path.join(process.cwd(), '.utide-save-grants');`

- L92 `export function hasPendingMerge(raw,session,key,now=Date.now()) {`

- L93 `try {`

- L94 `const token=JSON.parse(raw).mergeRevision;`

- L95 `if(typeof token!=='string' || token.length>4096)return false;`

- L96 `const [version,payload,signature,...extra]=token.split('.');`

- L97 `if(version!=='dr1' || extra.length)return false;`

- L98 `const expected=createHmac('sha256',key).update('utide-draft-revision-v1\n'+payload).digest('base64url');`

- L99 `const a=Buffer.from(expected),b=Buffer.from(signature);`

- L100 `if(a.length!==b.length || !timingSafeEqual(a,b))return false;`

- L101 `const claims=unb64u(payload);`

- L102 `return claims.session===session && Boolean(claims.blocked_jti) && now/1000<claims.exp && claims.exp<=now/1000+600;`

- L103 `}catch{return false;}`

#### `modules/wecom_entry/runtime/save-intent.mjs`

74 行。以下是机械定位项，未命中不代表不存在。

- L2 约束候选原文：`// user message. The model must never declare its own authorization: an intent grant is only`

- L3 约束候选原文：`// produced here, from text that came from the user, before any model rewriting.`

- L6 `const GENERATE_MAIL = /(?:写|生成|起草|准备|创建|做|拟|弄|来|给)?\s*(?:一?封|一份|一封|个)?\s*(?:邮件|开发信|推销信|回信|回复信|询盘回复|跟进邮件|会议总结|草稿|正文)/;`

- L7 `const GENERATE_VERB = /(?:帮我|请|给我|想要?|需要|麻烦)?\s*(?:写|生成|起草|准备|创建|拟(?:一)?(?:下|封|份)?|做一?下|来一?封|整(?:一)?理成)/;`

- L8 `const MODIFY_MAIL = /(?:修改|改(?:一)?(?:下|改)?|改写|重写|调整|缩短|改短|精简|润色|更新)(?:一)?(?:下|封|份)?\s*(?:邮件|开发信|正文|草稿|主题|内容)?/;`

- L9 `const MAIL_SUBJECT = /(?:邮件|开发信|推销信|回信|回复|询盘|草稿|正文|主题)/;`

- L10 `const BATCH_HINT = /(?:根据|按照|用|基于)?\s*(?:这|该|上|本)?\s*(?:份|个|张)?\s*(?:名单|表格|xlsx|XLSX|附件|批量|这些公司|上述公司|六家公司|多家公司)/;`

- L11 `const OPT_OUT = /(?:不要|不用|别|勿|无需|不|仅|只)\s*(?:保存|存|写入|创建草稿|生成草稿|存草稿|保存草稿|写入邮箱)/;`

- L12 `const PREVIEW_ONLY = /(?:只|仅)\s*(?:展示|预览|给我看|看看|显示|要正文|出正文|输出正文|是正文)|先(?:给我)?(?:看看|展示|预览|看一?下)|先不(?:要|用)?(?:保存|存)|看一?下(?:再)?(?:说|决定)/;`

- L13 `const SAVE_EXPLICIT = /(?:保存|存)(?:到|进|至)?(?:我(?:的)?(?:邮箱|草稿箱))?|存草稿|保存草稿|写进草稿箱/;`

- L15 `const RESEARCH_ONLY = /(?:调查|调研|查一?下|搜索|搜一下|找(?:一)?下|核实|看看这家|了解(?:一)?下)(?!.*(?:邮件|开发信|草稿))/;`

- L17 `function clean(text) {`

- L18 `return String(text || '').replace(/\s+/g, ' ').trim().slice(0, 2000);`

- L21 `export function classifySaveIntent(text, {batchActive = false} = {}) {`

- L22 `const value = clean(text);`

- L23 `if (!value) return null;`

- L25 `if (OPT_OUT.test(value) || PREVIEW_ONLY.test(value)) return 'no_save';`

- L26 `const mentionsMail = MAIL_SUBJECT.test(value);`

- L27 `const batch = BATCH_HINT.test(value);`

- L30 `if (/(?:^|[。！!，,；;\s])(?:请|帮我|麻烦|现在|立即|直接)*\s*(?:把|将|给|添加|附上|移除|删除|去掉|替换|更换)/u.test(value)`

- L34 `&& !/(?:不要|不用|别|勿|暂不|不需要)/u.test(value))return 'save';`

- L36 `if (batchActive && MODIFY_MAIL.test(value)) return 'save';`

- L37 `const generate = GENERATE_VERB.test(value) && (mentionsMail || batch);`

- L38 `const modify = MODIFY_MAIL.test(value) && (mentionsMail || batch);`

- L39 `if (!generate && !modify) {`

- L40 `if (SAVE_EXPLICIT.test(value) && mentionsMail) return 'save';`

- L41 `if (GENERATE_MAIL.test(value) && GENERATE_VERB.test(value)) return 'save';`

- L42 `return null;`

- L44 `if (RESEARCH_ONLY.test(value) && !mentionsMail) return null;`

- L45 `return 'save';`

- L49 `export function isNewTaskBoundary(text) {`

- L50 `const value = clean(text);`

- L51 `return /^(?:新任务|另外|另一个(?:问题|任务)|重新开始|取消附件)/.test(value)`

- L56 `export function classifySendIntent(text,{mailActive=false}={}) {`

- L57 `if(typeof text!=='string' || text.length>2000)return false;`

- L58 `const value=clean(text).replace(/\s+/gu,'');`

- L60 `const prefix='(?:(?:请|麻烦|帮我|现在|立即|直接|确认|马上|我想|我要|我需要))*';`

- L61 `const subject='(?:(?:这|该)封|当前(?:这封)?|刚才(?:的|那封))?(?:合并(?:后|后的)?)?(?:邮件|开发信|回信|草稿)';`

- L62 `const ending='(?:吧|即可|[。！!])*';`

- L63 `const action='(?:发送(?:出去)?|发出(?:去)?|寄出)';`

- L64 `const body='(?:(?:把|将)?'+subject+'(?:写好后|写好就|写好|生成后)?(?:直接|立即|现在|就|马上)?'+action`

- L66 `if(new RegExp('^'+prefix+body+ending+'$','u').test(value))return true;`

- L67 `return mailActive && (/^(?:现在|立即|确认|直接)(?:发送|发出|寄出)[。！!]?$/u.test(value)`

- L71 `export function classifyBatchSendIntent(text) {`

- L72 `if(typeof text!=='string'||text.length>2000)return false;`

- L73 `return /^(?:(?:请|现在|确认|批准|同意))*(?:发送(?:这批|本批)邮件|发送(?:这两封|这2封)(?:邮件)?|(?:把|将)(?:这批|本批)邮件发送出去|样稿通过并发送本批邮件)(?:吧|即可|[。！!])*$/u.test(clean(text).replace(/\s+/gu,''));`

#### `modules/wecom_entry/tools/install_mail_skills.py`

61 行。以下是机械定位项，未命中不代表不存在。

- L21 定义 `build_plan`，参数 `workspace`

- L27 条件 `not target.is_file()`

- L28 条件 `target.is_symlink() or not target.resolve().is_relative_to(workspace)`

- L31 条件 `before == after`

- L32 条件 `hashlib.sha256(before.replace(b'\r\n', b'\n')).hexdigest() not in known`

- L37 条件 `target.is_symlink() or not target.resolve().is_relative_to(workspace)`

- L39 条件 `target.exists() and target.read_bytes() != after`

- L40 条件 `hashlib.sha256(target.read_bytes().replace(b'\r\n', b'\n')).hexdigest() != RESEARCH_PREVIOUS`

- L43 条件 `not target.exists()`

- L46 定义 `main`，参数 ``

- L53 条件 `not plan`

- L54 条件 `not a.apply`

- L55 条件 `not a.backup_root`

- L61 条件 `__name__ == '__main__'`

- L27 `if not target.is_file(): raise ValueError('缺少已部署邮件Skill，请先核对工作区及参考资料：'+name)`

- L28 `if target.is_symlink() or not target.resolve().is_relative_to(workspace): raise ValueError('Skill路径指向工作区之外，停止。')`

- L33 `raise ValueError('现有Skill不是已核对版本，请人工合并，未修改：'+name)`

- L37 `if target.is_symlink() or not target.resolve().is_relative_to(workspace):raise ValueError('调查Skill路径超出工作区。')`

- L41 `raise ValueError('调查Skill存在自定义内容，停止覆盖。')`

- L44 `return plan`

- L53 `if not plan: print('同版邮件Skill已存在，未修改。');return`

- L54 `if not a.apply: print('邮件Skill可升级，仅检查，未修改：'+', '.join(plan));return`

#### `modules/wecom_entry/tools/patch_channel.py`

235 行。以下是机械定位项，未命中不代表不存在。

- L24 定义 `maybe`，参数 `monitor, old, new`

- L27 条件 `count == 0`

- L29 条件 `count != 1`

- L42 定义 `upgrade_task_context`，参数 `monitor`

- L45 条件 `old_import in monitor`

- L49 条件 `old in monitor`

- L53 条件 `compact in monitor`

- L56 条件 `expanded in monitor`

- L58 条件 `'applyTaskContext(ctxPayload, intakeText);' not in monitor`

- L60 条件 `not any((s in monitor for s in ['attachmentIntake, applyTaskContext, PAIRING_HINT } from "./utide-entry.mjs";', 'attachmentIntake, applyTaskContext, noteUserMessage, PAIRING_HINT } from "./utide-entry.mjs";']))`

- L66 条件 `'noteUserMessage({actor:frame.body.from.userid' not in monitor`

- L69 条件 `'noteUserMessage, PAIRING_HINT } from "./utide-entry.mjs";' not in monitor`

- L71 条件 `'noteUserMessage({actor:' not in monitor`

- L79 定义 `companion_updates`，参数 `plugin`

- L86 条件 `(plugin / target).exists()`

- L88 条件 `installed == expected`

- L90 条件 `name == 'save-grant.mjs'`

- L91 条件 `hashlib.sha256(installed).hexdigest() not in accepted`

- L106 条件 `name == 'utide-mail-batch.mjs'`

- L111 条件 `installed == expected`

- L112 条件 `hashlib.sha256(original).hexdigest() not in hashes`

- L118 定义 `build_patch`，参数 `plugin, helper`

- L121 条件 `meta.get('name') != '@wecom/wecom-openclaw-plugin' or meta.get('version') != '2026.7.2'`

- L125 条件 `MARKER in monitor or MARKER in dm`

- L126 条件 `MARKER in monitor and MARKER in dm`

- L128 条件 `installed == helper or hashlib.sha256(installed).hexdigest() in {V1_ENTRY_SHA256, V1_NO_WELCOME_ENTRY_SHA256, V2_WEATHER_ENTRY_SHA256, V2_SUMMARY_ENTRY_SHA256, V4_ENTRY_SHA256, V5_ENTRY_SHA256, ACCEPTANCE_V1_ENTRY_SHA256}`

- L131 条件 `installed != helper`

- L132 条件 `updated != monitor`

- L135 条件 `'// UTIDE_MAIL_BATCH_V2' not in monitor or '// UTIDE_WECOM_UI_V1' not in monitor`

- L210 定义 `main`，参数 ``

- L217 条件 `not args.plugin_dir.strip()`

- L221 条件 `not plan`

- L223 条件 `args.node_container`

- L224 定义 `check`，参数 `data`

- L227 条件 `not args.apply`

- L229 条件 `not args.backup_root`

- L235 条件 `__name__ == '__main__'`

- L18 `# Actual server v1 differs only by the explicit early return disabling welcomes.`

- L28 `return monitor`

- L30 `raise ValueError('源文件与已验证结构不匹配，未修改；需核对现有通道代码。')`

- L31 `return monitor.replace(old, new, 1)`

- L59 `raise ValueError('附件上下文结构未核对，停止升级；请提供脱敏源码核对。')`

- L62 `raise ValueError('附件上下文导入未核对，停止升级。')`

- L70 `raise ValueError('可信任务标识导入未写入，停止升级。')`

- L72 `raise ValueError('可信任务标识调用未写入，停止升级。')`

- L76 `return monitor`

- L92 `raise ValueError('未知入口依赖版本，停止升级：'+name)`

- L108 约束候选原文：`# Hashes above refer to source before its import is relocated for installation.`

- L113 `raise ValueError('已有展示/名单helper不是已核对版本，请先核对，未修改：'+name)`

- L115 `return plan`

- L122 `raise ValueError('只支持已核对的企微通道2026.7.2，未修改。')`

- L133 `return plan`

- L134 `raise ValueError('发现不同版本或不完整入口补丁，请核对备份，未修改。')`

- L136 `raise ValueError('请先安装已核对的名单V2与展示补丁，再安装入口补丁。')`

- L139 `dm=once(dm,'if (dmPolicy === "pairing") {','if (dmPolicy === "pairing") {\n        if (params.probeOnly) return { allowed: false };')`

- L147 `return null;`

- L154 `return null;`

- L161 `return null;`

- L185 `return;`

- L194 `return;`

- L207 `return {**companion_updates(plugin),'dist/src/monitor.js':monitor.encode(),'dist/src/dm-policy.js':dm.encode(),HELPER:helper}`

- L222 `print('同版入口补丁已安装，未重复修改。');return`

- L228 `print('入口顺序、通道结构及语法检查通过。仅检查，未修改。');return`

#### `openclaw-handoff/channel-ui/utide-mail-batch.mjs`

63 行。以下是机械定位项，未命中不代表不存在。

- L8 `export async function importMailBatch(ctx,fetcher=fetch) {`

- L9 `const types={'application/pdf':'pdf','application/vnd.openxmlformats-officedocument.wordprocessingml.document':'docx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet':'xlsx'};`

- L10 `const files=(ctx.mediaList??[]).filter(m=>/\.(pdf|docx|xlsx)$/i.test(m.path??'') || types[m.contentType]);`

- L11 `if (!files.length) return null;`

- L12 `const actor=ctx.frame?.body?.from?.userid;`

- L13 `if (ctx.chatType!=='direct' || ctx.frame?.body?.chattype!=='single' || !actor) return null;`

- L14 `const config=ctx.config?.plugins?.entries?.['utide-crm-tools']?.config;`

- L16 `try {`

- L18 `channel:'wecom',actor,sessionKey:ctx.route?.sessionKey});`

- L21 `if (!String(ctx.route?.agentId??'').startsWith('wecom-crm')) return null;`

- L22 `return {error:true,message:'文件接收被拒绝，请核对机器人账号与后台绑定。'};`

- L24 `try {`

- L25 `if (files.length!==1) throw new Error('one file at a time');`

- L26 `const progress=async text=>{ try { await ctx.onProgress?.(text); } catch { /* Presentation must not affect intake. */ } };`

- L28 `const key=(await readFile(bridge.keyPath,'utf8')).trim();`

- L29 `if (!key) throw new Error('missing key');`

- L30 `const path='/api/agent/files/upload';`

- L31 `const post=async data=>{`

- L32 `const body=JSON.stringify(data),ts=String(Math.floor(Date.now()/1000)),nonce=randomBytes(16).toString('hex');`

- L33 `const canonical=[ts,nonce,'POST',path,actor,'single',createHash('sha256').update(body).digest('hex')].join('\n');`

- L34 `const response=await fetcher(bridge.origin+path,{method:'POST',redirect:'error',signal:AbortSignal.timeout(30000),body,headers:{`

- L38 `const result=await response.json().catch(()=>({}));`

- L39 `if (!response.ok) return {error:true,message:response.status===400 && typeof result.detail==='string'?result.detail:'文件接收被拒绝，请核对本人权限及后台配置。'};`

- L40 `return result;`

- L42 `const preflight=await post({preflight:true});`

- L43 `if (preflight.error) return preflight;`

- L45 `const file=await open(files[0].path,constants.O_RDONLY|(constants.O_NOFOLLOW??0));`

- L47 `try {`

- L48 `const stat=await file.stat();`

- L49 `if (!stat.isFile()||stat.size>8*1024*1024) throw new Error('oversize');`

- L51 `if (content.length>8*1024*1024) throw new Error('oversize');`

- L53 `const filename=/\.(pdf|docx|xlsx)$/i.test(files[0].path)?basename(files[0].path):'附件.'+types[files[0].contentType];`

- L55 `const result=await post({filename,content:content.toString('base64')});`

- L56 `if (result.error && result.message?.includes('多张非空工作表')) {`

- L59 `return result;`

- L61 `return {error:true,message:'文件接收未完成。请每次上传一个8MB以内的PDF、DOCX或XLSX，核对本人权限及后台连接。'};`

#### `openclaw-handoff/channel-ui/utide-wecom-ui.mjs`

176 行。以下是机械定位项，未命中不代表不存在。

- L2 `const uiFrames = new WeakSet();`

- L3 `export const isUiTurn = (route, chatType) => ['wecom-crm','wecom-crm-production'].includes(route?.agentId) && chatType === 'direct';`

- L4 `export function enableUiFrame(frame) { uiFrames.add(frame); }`

- L6 `function jsonEnd(text, start) {`

- L9 `const c = text[i];`

- L10 `if (quote) {`

- L11 `if (escaped) escaped = false;`

- L12 `else if (c === '\\') escaped = true;`

- L13 `else if (c === quote) quote = '';`

- L15 `else if (c === '{' || c === '[') depth++;`

- L16 `else if ((c === '}' || c === ']') && --depth === 0) return i + 1;`

- L18 `return text.length;`

- L21 `export function sanitizeUiText(value, { preview = false } = {}) {`

- L22 `const text = String(value ?? '');`

- L23 `const lines = text.split('\n'), output = [];`

- L25 `const open = lines[i].match(/^\s*(`{3,}|~{3,})([\w-]*)\s*(.*)$/);`

- L26 `if (!open) {`

- L27 `if (!(preview && i === lines.length - 1 && /^\s*`{1,2}\s*$/.test(lines[i]))) output.push(lines[i]);`

- L30 `const closing = new RegExp(`^\\s*${open[1][0]}{${open[1].length},}\\s*$`);`

- L33 `const content = [open[3], ...lines.slice(i + 1, end)].join('\n').trim();`

- L34 `const language = open[2].toLowerCase();`

- L35 `const hidden = /^(json|jsonc|template[_-]?card|wecom[_-]?card)$/.test(language)`

- L38 `if (!hidden) output.push(...lines.slice(i, Math.min(end + 1, lines.length)));`

- L41 `const fenced = output.join('\n');`

- L42 `const startRe = /(?:^|\n)[ \t]*([{[])/g;`

- L45 `const start = match.index + match[0].length - 1;`

- L46 `if (!/["'](?:card_type|template_card|mail_action|lead_action|mail_batch_action|confirmation_token)["']\s*:/.test(fenced.slice(start, start + 256))) continue;`

- L51 约束候选原文：`// Presentation only: repair a missing boundary before a bold numbered heading.`

- L53 `const visible = result + fenced.slice(cursor);`

- L55 `const separated = visible.split('\n').map(line => {`

- L56 `if (/^\s*(`{3,}|~{3,})/.test(line)) { code = !code; return line; }`

- L57 `return code ? line : line.replace(/(\S)[ \t]*(?=\*\*\d{1,3}[.、][ \t]+\S)/g, '$1\n\n')`

- L62 `return tablesToLists(separated);`

- L65 `function tablesToLists(text) {`

- L66 `const lines=text.split('\n'),out=[];`

- L68 `const cells=line=>/^\s*\|.*\|\s*$/.test(line)`

- L71 `if(/^\s*(`{3,}|~{3,})/.test(lines[i])){code=!code;out.push(lines[i]);continue;}`

- L72 `if(code){out.push(lines[i]);continue;}`

- L73 `const header=cells(lines[i]),next=cells(lines[i+1]||'');`

- L74 `const delimiter=next?.every(value=>/^:?-{3,}:?$/.test(value));`

- L75 `if(!header || header.length<2 || !next || next.length!==header.length`

- L79 `const row=cells(lines[cursor]);if(!row||row.length!==header.length)break;`

- L80 `if(row.every(value=>/^:?-{3,}:?$/.test(value)))break;`

- L81 `if(/^(?:项目|字段)$/.test(header[0]))records.push(`• ${row[0]}：${row[1]}${row.slice(2).map((value,index)=>value?`（${header[index+2]}：${value}）`:'').join('')}`);`

- L82 `else records.push(row.map((value,index)=>value?`${index===0?'• ':''}${header[index]}：${value}`:'').filter(Boolean).join('\n'));`

- L85 `if(!records.length){out.push(lines[i]);continue;}`

- L88 `return out.join('\n');`

- L91 `export function uiText(frame, text, finish = false) {`

- L92 `if (!uiFrames.has(frame)) return text;`

- L93 `return sanitizeUiText(text, { preview: !finish }).trim()`

- L97 `function toolStage(name, args) {`

- L98 `const tool = String(name ?? '').split(/[./]/).at(-1);`

- L99 `if (tool === 'read') return '正在读取本次任务所需资料。';`

- L100 `if (tool === 'web_search') return '正在查询公开资料。';`

- L101 `if (tool === 'web_fetch') return '正在核实网页内容。';`

- L102 `if (['search_query','search','web_search_exa'].includes(tool)) return '正在查询公开资料。';`

- L103 `if (['open','fetch','crawl','scrape'].includes(tool)) return '正在读取网页资料。';`

- L104 `if (['exec','exec_command','run','bash'].includes(tool)) return '正在执行查询或资料处理步骤，等待返回。';`

- L105 `if (['utide_search_customers', 'utide_search_contacts', 'utide_search_ai_customers'].includes(tool)) return '正在查询你可访问的客户资料。';`

- L106 `if (tool === 'utide_agent_command') {`

- L107 `const batch=args?.mail_batch_action?.action;`

- L108 `if (batch==='status') return '正在查询邮件名单批次的实际进度与逐条结果。';`

- L109 `if (batch==='generate') return '正在提交邮件建议生成任务；随后查询批次实际进度。';`

- L110 `if (batch==='review') return '正在准备所选邮件的审核预览，等待你确认。';`

- L111 `if (batch==='resume') return '正在恢复邮件名单任务，核对已处理与待处理记录。';`

- L112 `if (batch==='edit') return '正在更新你指定的邮件建议。';`

- L113 `if (batch==='exclude') return '正在排除你指定的名单记录。';`

- L114 `const lead=args?.lead_action?.action;`

- L115 `if (lead==='ensure') return '正在查重，核对并登记本人线索。';`

- L116 `if (lead==='search') return '正在查询本人销售线索。';`

- L117 `if (lead==='convert') return '正在准备转客户预览，等待你审核。';`

- L118 `if (args?.mail_action?.action==='draft') return '正在准备邮箱草稿预览，等待你审核。';`

- L119 `if (typeof args?.confirmation_token==='string') {`

- L120 `if (args.confirmation_token.startsWith('lc.')) return '正在执行你已确认的线索转客户操作。';`

- L121 `if (args.confirmation_token.startsWith('mp.')) return '正在保存你已审核的邮箱草稿。';`

- L123 `return '正在处理你的业务操作。';`

- L125 `return '正在执行本次任务所需操作。';`

- L128 `export function createProgress({ enabled = false, send, readText = () => '', warn = () => {}, intervalMs = 15000, minGapMs = 1000, sendTimeoutMs = 4000 }) {`

- L131 `if (!active || inFlight || Date.now() - lastSent < minGapMs) return false;`

- L132 `const prefix = sanitizeUiText(partialText || readText(), { preview: true }).trim();`

- L133 `const line = heartbeat ? `仍在处理：${phase.replace(/^已开始：/, '')}` : phase;`

- L134 `const text = prefix ? `${prefix}\n\n${line}` : line;`

- L136 `const task = Promise.resolve().then(() => {`

- L137 `if (!active) return 'skipped';`

- L138 `return Promise.race([`

- L143 `if (result === 'skipped') return false;`

- L145 `return true;`

- L146 `}).catch(() => { warn('阶段提示暂未送达，继续处理请求。'); return false; }).finally(() => clearTimeout(deadline));`

- L148 `try { return await task; }`

- L149 `finally { if (inFlight === task) inFlight = null; }`

- L151 `return {`

- L153 `if (!enabled || active) return false;`

- L155 `if (intervalMs > 0) {`

- L159 `return publish();`

- L161 `toolStart(event) { phase = toolStage(event?.name,event?.args); return publish(); },`

- L163 `if (!active || !payload || (payload.phase && !['commentary','final','answer'].includes(payload.phase))) return false;`

- L164 `if (typeof payload.text !== 'string' || !payload.text.trim()) return false;`

- L167 `return publish();`

- L169 `toolResult() { phase = '正在整理已返回的信息。'; return publish(); },`

- L173 `if (inFlight) await inFlight;`

#### 本批文件里我没把握的地方
本批为机械定位，实际调用关系、隐式分支及部署加载情况需另行核验。

### 补充第 7 批（2 个）

#### `utide-crm-tools/mail-review.mjs`

61 行。以下是机械定位项，未命中不代表不存在。

- L4 `const file=(dir,actor,session,kind)=>path.join(dir,kind,createHash('sha256').update(JSON.stringify([actor,session])).digest('hex')+'.json');`

- L7 `export function bindSendingReview(dir,actor,session,key,token,now=Date.now()){`

- L8 `const review=verifyReview(token,actor,session,key,'send_review',now);`

- L9 `if(!review)return false;`

- L10 `const target=file(dir,actor,session,'sending');`

- L12 `try{`

- L13 `const original=fs.readFileSync(target,'utf8');`

- L14 `const current=JSON.parse(original).token;`

- L15 `const [v,p,s,...extra]=current.split('.');`

- L16 `if(v!=='v1'||!p||!s||extra.length)return false;`

- L17 `const expected=Buffer.from(createHmac('sha256',key).update('utide-save-grant-v1\n'+p).digest('base64url'));`

- L18 `const provided=Buffer.from(s);`

- L19 `if(expected.length!==provided.length||!timingSafeEqual(expected,provided))return false;`

- L20 `const c=JSON.parse(Buffer.from(p,'base64url'));`

- L21 `if(c.v!==1||c.actor!==actor||c.session!==session||c.task!==review.task||c.intent!=='send'`

- L23 `||c.exp<=now||c.iat>now+60000||c.exp<=c.iat||c.exp-c.iat>3600000)return false;`

- L24 `const payload=Buffer.from(JSON.stringify({...c,scope:review.scope})).toString('base64url');`

- L25 `const narrowed='v1.'+payload+'.'+createHmac('sha256',key).update('utide-save-grant-v1\n'+payload).digest('base64url');`

- L27 `if(fs.readFileSync(target,'utf8')!==original)return false;`

- L30 `fs.renameSync(temp,target);return true;`

- L31 `}catch{return false;}finally{if(temp)try{fs.unlinkSync(temp);}catch{}}`

- L33 `export function verifyReview(token,actor,session,key,kind,now=Date.now()){`

- L34 `try{`

- L35 `if(!['send_review','cleanup_review'].includes(kind)||typeof token!=='string'||token.length>4096)return null;`

- L36 `const [v,p,s,...extra]=token.split('.');if(v!=='v1'||!p||!s||extra.length)return null;`

- L37 `const a=Buffer.from(createHmac('sha256',key).update('utide-save-grant-v1\n'+p).digest('base64url')),b=Buffer.from(s);`

- L38 `if(a.length!==b.length||!timingSafeEqual(a,b))return null;`

- L39 `const c=JSON.parse(Buffer.from(p,'base64url'));`

- L40 `if(c.actor!==actor||c.session!==session||c.intent!==kind||!Number.isFinite(c.iat)||!Number.isFinite(c.exp)||c.exp<=now||c.iat>now+60000||c.exp-c.iat>3600000||!c.scope)return null;`

- L41 `if(kind==='send_review' && (typeof c.scope.draft_id!=='string'||typeof c.scope.raw_hash!=='string'||!/^[a-f0-9]{64}$/.test(c.scope.subject_hash)))return null;`

- L42 `return c;`

- L43 `}catch{return null;}`

- L45 `export function rememberReview(dir,actor,session,key,token,kind){`

- L46 `if(!verifyReview(token,actor,session,key,kind))return;`

- L47 `const target=file(dir,actor,session,kind);fs.mkdirSync(path.dirname(target),{recursive:true,mode:0o700});`

- L48 `const temp=target+'.'+process.pid+'.'+Date.now()+'.tmp';fs.writeFileSync(temp,JSON.stringify({token}),{mode:0o600,flag:'wx'});fs.renameSync(temp,target);`

- L50 `export function takeReview(dir,actor,session,key,kind,now=Date.now()){`

- L51 `const target=file(dir,actor,session,kind);`

- L52 `try{return verifyReview(JSON.parse(fs.readFileSync(target,'utf8')).token,actor,session,key,kind,now);}`

- L53 `catch{return null;}finally{try{fs.unlinkSync(target);}catch{}}`

- L55 `export function matchesReviewedSubject(text,subjectHash){`

- L56 `if(typeof text!=='string'||text.length>1000)return false;`

- L57 `const m=text.trim().match(/^(.{1,320}?)[，,：:]?(?:请)?(?:将|把)草稿箱(?:中|里|中的|里的)?(?:这|这一|该)封(?:邮件|草稿)(?:直接)?发送(?:出去)?[。！!]?$/u);`

- L58 `if(!m || /[\r\n]/u.test(m[1]))return false;`

- L59 `const title=m[1].replace(/^[《「“"]|[》」”"]$/gu,'').replace(/\s+/gu,'').replace(/[，,：:]$/u,'');`

- L60 `return createHash('sha256').update(title).digest('hex')===subjectHash;`

#### `utide-crm-tools/turn-guard.mjs`

65 行。以下是机械定位项，未命中不代表不存在。

- L7 `const signature=(key,token)=>createHmac('sha256',key).update('utide-turn-stop-v1\n'+token).digest('hex');`

- L8 `export function blockTurn(dir,actor,session,key,token){`

- L9 `if(!token || readGrant(dir,actor,session,key)!==token)return;`

- L10 `const file=grantFile(dir,actor,session);`

- L11 `const parsed=JSON.parse(fs.readFileSync(file,'utf8'));`

- L12 `if(parsed.token!==token)return;`

- L15 `export function turnBlocked(dir,actor,session,key,token){`

- L16 `if(!token || readGrant(dir,actor,session,key)!==token)return false;`

- L17 `try{`

- L18 `const state=JSON.parse(fs.readFileSync(grantFile(dir,actor,session),'utf8'));`

- L19 `const a=Buffer.from(signature(key,token)),b=Buffer.from(state.stopped||'');`

- L20 `return a.length===b.length && timingSafeEqual(a,b);`

- L21 `}catch{return false;}`

- L24 `export function rememberMergeConflict(dir,actor,session,key,token,revision){`

- L25 `if(!token || readGrant(dir,actor,session,key)!==token || typeof revision!=='string' || revision.length>4096)return;`

- L26 `const file=grantFile(dir,actor,session);`

- L27 `const state=JSON.parse(fs.readFileSync(file,'utf8'));`

- L28 `if(state.token===token)fs.writeFileSync(file,JSON.stringify({...state,mergeRevision:revision}),{mode:0o600});`

- L30 `export function researchToolDecision(tool,task){`

- L31 `if(!['exec','process','browser','web_fetch','web_search','nodes'].includes(tool))return;`

- L32 `if(typeof task==='string' && /(?::research|:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i.test(task))`

- L33 `return {block:true,blockReason:'当前为公司调查任务。统一用utide_agent_command的research_action：company_start接收单家、多家或本人batch_id，company_status读取，company_step核对并续查。禁止通过命令、浏览器或其他联网工具绕过预算；无需指定渲染工具。'};`

- L36 约束候选原文：`// Recover the batch boundary after Gateway restart only from an authorized status response.`

- L38 `export function rememberBatch(dir,actor,session,key,batchId){`

- L39 `if(!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(batchId))return;`

- L40 `const contextDir=path.join(dir,'contexts');`

- L41 `const token=readGrant(contextDir,actor,session,key);`

- L42 `if(!token)return;`

- L43 `const claims=JSON.parse(Buffer.from(token.split('.')[1],'base64url').toString('utf8'));`

- L44 `if(/:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(claims.task))return;`

- L45 `const payload=Buffer.from(JSON.stringify({...claims,intent:'no_save',task:claims.task+':'+batchId})).toString('base64url');`

- L46 `const signature=createHmac('sha256',key).update('utide-save-grant-v1\n'+payload).digest('base64url');`

- L51 `export function rememberBatchSendReview(dir,actor,session,key,token) {`

- L52 `if(typeof token!=='string'||token.length>4096)return;`

- L53 `try {`

- L54 `const [version,payload,signature,...extra]=token.split('.');`

- L55 `if(version!=='v1'||extra.length)return;`

- L56 `const expected=createHmac('sha256',key).update('utide-save-grant-v1\n'+payload).digest('base64url');`

- L57 `const a=Buffer.from(expected),b=Buffer.from(signature||'');`

- L58 `if(a.length!==b.length||!timingSafeEqual(a,b))return;`

- L59 `const claims=JSON.parse(Buffer.from(payload,'base64url'));`

- L60 `if(claims.actor!==actor||claims.session!==session||claims.intent!=='batch_review'||claims.exp<=Date.now())return;`

- L61 `const folder=path.join(dir,'batch-review');fs.mkdirSync(folder,{recursive:true,mode:0o700});`

- L62 `const file=grantFile(folder,actor,session),temp=file+'.'+process.pid+'.'+Date.now()+'.tmp';`

#### 本批文件里我没把握的地方
本批为机械定位，实际调用关系、隐式分支及部署加载情况需另行核验。

### 暂仅保留路径（未列入本轮正文）

- AGENTS.md
- archive/app/agent/ui.py
- archive/app/api_backup.py
- archive/app/sync_engine_old.py
- archive/app/wechat/wechat_doc_info_service.py
- archive/intelligence_service_fda_legacy.py
- archive/test_fda_service_legacy.py
- compose.dev.ecr.yml
- compose.dev.yml
- compose.mail-production.yml
- compose.mail-test.yml
- compose.research-quality.yml
- deploy/market-intelligence/compose.yaml
- dev_supervisor.py
- docker-compose.external-db.yml
- docker-compose.intelligence.yml
- docker-compose.server-dual-network.yml
- docker-compose.server-network.yml
- docker-compose.yml
- docs/.obsidian/app.json
- docs/.obsidian/appearance.json
- docs/.obsidian/core-plugins.json
- docs/.obsidian/workspace.json
- docs/archive/2026-10-26/archive-manifest.json
- docs/archive/2026-10-26/merge-manifest.json
- docs/crm-unified-verification-20261103.json
- docs/handoff-prompt-crm-card-r12-20261103.md
- docs/handoff-prompt-crm-confirm-paging-20261102.md
- docs/handoff-prompt-send-auth-20261102.md
- docs/handoff-prompt-session-freshness-20261102.md
- mcp/crm_server.py
- modules/iqs_search/budget.test.mjs
- modules/iqs_search/quality.test.mjs
- modules/iqs_search/runner.test.mjs
- modules/wecom_entry/tests/fixtures/dispatch.mjs
- modules/wecom_entry/tests/fixtures/rules-server-20261024.md
- modules/wecom_entry/tests/fixtures/rules-v4.md
- modules/wecom_entry/tests/fixtures/rules-v5-expanded.md
- modules/wecom_entry/tests/fixtures/server-20261024/package.json
- modules/wecom_entry/tests/test_mail_skills_install.py
- modules/wecom_entry/tests/test_patch.py
- modules/wecom_entry/tests/test_rules.py
- modules/wecom_entry/tests/test_task_boundary.mjs
- notification-delivery.mjs
- openclaw-handoff/dual-agent.config.fragment.json
- openclaw-handoff/openclaw.config.sanitized.json
- package-lock.json
- package.json
- scripts/accept_crm_r13_2.py
- scripts/apc_poc.py
- scripts/apc_to_ai_leads.py
- scripts/apc_us_collector.py
- scripts/audit_crm_relationships.py
- scripts/audit_intelligence_runs.py
- scripts/backfill_ai_screening_status_wecom.py
- scripts/backfill_fda_503b_ai_leads.py
- scripts/backfill_linked_intelligence_runs.py
- scripts/backfill_screening_contacts_from_evidence.py
- scripts/backup_mail_sending_client.py
- scripts/batch_score_leads.py
- scripts/bind_mail_account.py
- scripts/build_company_research_release.py
- scripts/build_crm_r12_release.py
- scripts/build_crm_r13.py
- scripts/build_development_source_zip.py
- scripts/build_draft_identity_fix.py
- scripts/build_html_draft_fix.py
- scripts/build_intelligence_package.py
- scripts/build_live_draft_merge.py
- scripts/build_mail_acceptance_fix.py
- scripts/build_mail_conversation.py
- scripts/build_mail_html_browserless_release.py
- scripts/build_mail_optimization_candidate.py
- scripts/build_mail_optimization_v4.py
- scripts/build_mail_pilot_package.py
- scripts/build_mail_rehearsal_package.py
- scripts/build_mail_release_v5.py
- scripts/build_mail_send_auth_20261102.py
- scripts/build_mail_sending_release.py
- scripts/build_mail_signature_hotfix.py
- scripts/build_mail_tools_images.py
- scripts/build_mail_usage_compact.py
- scripts/build_shared_agent_isolation_package.py
- scripts/build_shared_crm_release.py
- scripts/build_unified_20261031.py
- scripts/build_unified_20261031_r10.py
- scripts/build_unified_20261031_r10_1.py
- scripts/build_unified_20261031_r7.py
- scripts/build_unified_20261031_r8.py
- scripts/build_unified_20261031_r9.py
- scripts/build_unified_mail_package.py
- scripts/build_wecom_task_display_fix.py
- scripts/build_wecom_v5_compact_rules.py
- scripts/build_wecom_v5_compat_fix.py
- scripts/build_wecom_v5_rules_fix.py
- scripts/cleanup_test_customers.py
- scripts/configure_mail_sending.py
- scripts/create_wecom_mail_drafts.py
- scripts/deploy_crm_r12_2.py
- scripts/deploy_crm_r13.py
- scripts/deploy_mail_release.py
- scripts/diagnose_batch_rejections.py
- scripts/diagnose_draft_identity.py
- scripts/diagnose_live_draft_headers.py
- scripts/diagnose_mail_acceptance.py
- scripts/diagnose_mail_confirmations.py
- scripts/diagnose_mail_draft_lookup.py
- scripts/diagnose_mail_exec.py
- scripts/diagnose_mail_token_root_cause.py
- scripts/diagnose_mail_usage.py
- scripts/diagnose_openclaw_session.mjs
- scripts/diagnose_research_cache.py
- scripts/diagnose_send_draft.py
- scripts/diagnose_send_grant.sh
- scripts/enable_mail_browserless.py
- scripts/enrich_company_contact_channels.py
- scripts/enrich_company_contacts.py
- scripts/enrich_company_websites.py
- scripts/generate_b_lead_email_drafts.py
- scripts/import_apc_candidates.py
- scripts/import_wecom_customer_snapshot.py
- scripts/import_wecom_email_signature.py
- scripts/inspect_crm_rules_refresh.py
- scripts/install_compact_mail_skill.py
- scripts/install_mail_conversation.py
- scripts/install_mail_operations.py
- scripts/install_mail_sending_channel.py
- scripts/install_unified_channel.py
- scripts/install_wecom_task_display_fix.py
- scripts/mail_operations.py
- scripts/manage_mail_stack.py
- scripts/manage_mail_sync.py
- scripts/mark_market_intelligence_candidates.py
- scripts/market_intelligence_to_leads.py
- scripts/migrate_mail_production.py
- scripts/migrate_sales_leads.py
- scripts/monitor_wecom_email_replies.py
- scripts/openclaw_search_intelligence.py
- scripts/patch_attachment_order.py
- scripts/patch_wecom_mail_batch.py
- scripts/patch_wecom_ui.py
- scripts/plan_intelligence_history.py
- scripts/preflight_mail_send_auth.py
- scripts/prepare_crm_intake_blockers.py
- scripts/prepare_mail_acceptance_fix.py
- scripts/prepare_mail_stack.py
- scripts/prepare_openclaw_dual_config.py
- scripts/prepare_production_mail_idle.py
- scripts/probe_wecom_mail_mcp.py
- scripts/prune_mail_research.py
- scripts/publish_crm_rules.py
- scripts/reconcile_intelligence_links.py
- scripts/reconcile_screening_against_customer_snapshot.py
- scripts/record_lead_screening_outcome.py
- scripts/repair_intelligence_run_links.py
- scripts/report_lead_screening_performance.py
- scripts/run_apc_source_sync.py
- scripts/run_crm_four_sync.py
- scripts/run_daily_intelligence.py
- scripts/run_fda_503b_lead_linking.py
- scripts/run_fda_503b_lead_linking_local.py
- scripts/source_to_leads.py
- scripts/sync_b_email_drafts_to_wecom.py
- scripts/sync_customers_to_wecom.py
- scripts/test_apc_browser.py
- scripts/test_drugsfda.py
- scripts/test_drugsfda_repository.py
- scripts/test_enforcement_repository.py
- scripts/test_intelligence_service.py
- scripts/test_label_repository.py
- scripts/test_lead_screening_v2.py
- scripts/test_lead_signal_idempotency.py
- scripts/test_local_agent.py
- scripts/test_market_intelligence_code.py
- scripts/test_market_intelligence_scheduler.py
- scripts/test_ndc_repository.py
- scripts/test_orangebook.py
- scripts/test_orangebook_repository.py
- scripts/test_outreach_workbench.py
- scripts/test_shortages_repository.py
- scripts/test_wecom_user_field.py
- scripts/verify_crm_r13_2.py
- stop_dev.py
- tests/test_access_api_postgres.py
- tests/test_attachment_order.mjs
- tests/test_batch_score_leads.py
- tests/test_bridge_transport.py
- tests/test_company_research.py
- tests/test_conversation.mjs
- tests/test_conversation_release.py
- tests/test_crm_batch_resume.py
- tests/test_crm_batch_states.py
- tests/test_crm_four_sync.py
- tests/test_crm_identity_review.py
- tests/test_crm_intake_extraction.py
- tests/test_crm_intake_similar.py
- tests/test_crm_pairing_lifecycle.py
- tests/test_crm_r12_release.py
- tests/test_crm_r13_deploy.py
- tests/test_crm_rule_release.py
- tests/test_draft_recovery.py
- tests/test_enable_mail_browserless.py
- tests/test_fda_lead_linking.py
- tests/test_html_browserless_release.py
- tests/test_html_draft_package.py
- tests/test_intelligence_history_registry.py
- tests/test_intelligence_package.py
- tests/test_intelligence_package_cli.py
- tests/test_intelligence_package_postgres.py
- tests/test_intelligence_release.py
- tests/test_intelligence_scoped_sync.py
- tests/test_live_draft_header_diagnostics.py
- tests/test_mail_attachment_workflow.py
- tests/test_mail_auto_save.py
- tests/test_mail_batch.py
- tests/test_mail_batch_api.py
- tests/test_mail_batch_draft_link.py
- tests/test_mail_batch_postgres.py
- tests/test_mail_batch_preview.py
- tests/test_mail_batch_xlsx.py
- tests/test_mail_draft_identity.py
- tests/test_mail_draft_merge.py
- tests/test_mail_future_sync.py
- tests/test_mail_generation_usage.py
- tests/test_mail_idle.py
- tests/test_mail_operations.py
- tests/test_mail_pilot.py
- tests/test_mail_pilot_api.py
- tests/test_mail_pilot_postgres.py
- tests/test_mail_production_migration.py
- tests/test_mail_research.py
- tests/test_mail_research_prune.py
- tests/test_mail_review.mjs
- tests/test_mail_sales_intake.py
- tests/test_mail_send_postgres.py
- tests/test_mail_sending.py
- tests/test_mail_sending_batch.py
- tests/test_mail_sending_release.py
- tests/test_mail_standalone.py
- tests/test_mail_token_receipt.py
- tests/test_mail_usage_package.py
- tests/test_manage_mail_sync.py
- tests/test_native_rules_refresh.mjs
- tests/test_openclaw_dual_config.py
- tests/test_prepare_mail_stack.py
- tests/test_production_mail_idle.py
- tests/test_r9_monitor_baseline.py
- tests/test_research_quality.py
- tests/test_resource_permissions.py
- tests/test_sales_lead_mail.py
- tests/test_sales_leads.py
- tests/test_sales_leads_postgres.py
- tests/test_shared_agent_mail_isolation.py
- tests/test_unified_crm_r9_release.py
- tests/test_wecom_mail_batch.mjs
- tests/test_wecom_ui_dispatch.mjs
- tests/test_wecom_ui_patch.py
- utide-crm-tools/package-lock.json
- utide-crm-tools/src/index.test.ts
- wecom-bot.mjs
