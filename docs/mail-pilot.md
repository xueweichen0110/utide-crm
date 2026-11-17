# 两人共用OpenClaw的邮箱试验

本轮改动、已实现功能与服务器启用前置条件，见 [邮箱模块交接清单](mail-module-handoff.md)。

暂缓真实CRM同步时如何测试、Message-ID约束说明、Docker Nginx和后端启动顺序，见 [服务器测试指南](mail-server-test-guide.md)。

范围：本人邮箱历史/增量同步→读取询盘供OpenClaw生成回复→完整草稿预览→本人确认→IMAP写草稿→销售在邮箱修改/发送→同步实际已发送正文。聊天可提出新版草稿，重新确认后替换原草稿。没有SMTP代码或聊天自动发送能力。

代码测试不等于服务器已部署。当前新增功能默认关闭，开发者必须先在隔离库和测试邮箱验收；沿用OpenClaw2026.9.5，不升级现网实例。

## 启用前检查

1. 明确两名销售的真实企微UserID与独立邮箱；管理员配置，不由模型参数指定。两人的签名与授权码通过现有HTTPS“配置我的邮箱”页保存。
2. 确认测试PostgreSQL存在agent_users、customers、contacts、lead_screening_results、outreach_email_events及用户现有customer_email_interactions，并核对013/009字段。权限三表缺失时，可在核对agent_users字段后使用 `sql/015_resource_permissions_schema_only.sql`，它不创建员工、不修改角色、不自动授权。不要直接套用带历史管理员授权的015原脚本，也不把dev/init.sql应用到现网。
3. 016已按用户提供的现有DDL调整：在备份后的测试库扩展customer_email_interactions，新增两张mail_pilot业务表及一个兼容视图。它还会允许空Message-ID并移除原全局唯一约束，须先核对其他程序是否依赖该约束/使用ON CONFLICT(message_id)；不使用CASCADE，不删除历史数据。示例：`psql -v ON_ERROR_STOP=1 -f sql/016_mail_pilot.sql`，连接通过维护者安全配置提供；不得默认连接生产。若旧版mail_pilot_messages实体表已建立，迁移会主动停止，必须先人工对账，不覆盖或删除旧表。
4. 确认每人crm/ai_crm只有read_own、按需要write_own，以及自己 `mail:邮箱地址` 的read_own/write_own。邮件授权不能替代客户归属。首期禁止将真实销售设成全资源管理员来“跑通”。

用户已确认业务表salesperson_userid是企微UserID（varchar），可直接与可信企微身份对齐。agent_users.crm_salesperson_userid应对应同一个实际UserID，无需另建销售编号体系；仍保留该现有映射列兼容代码。邮件互动表salesperson_id是另一个BIGINT列，不与salesperson_userid混用，未核实来源前不自动填充或转换。
5. 核对邮箱服务器实际已发送/草稿目录名称；目录名填IMAP识别的值，非固定认为中文界面名称等同服务器路径。两个目录不同于INBOX且互不相同。
6. 只启动一个企微接收入口。若用OpenClaw通道，不能同时用同一机器人账号启动wecom-bot。原MCP的退役需按部署事实处理，不通过关闭后端鉴权适配。

## 接入现有服务器OpenClaw的顺序

链路为：企微私聊 → OpenClaw的wecom-crm Agent → utide-crm-tools → FastAPI → PG/各人企微邮箱；另由单一后台同步任务读收件箱/已发送目录并更新PG。OpenClaw负责生成文字，邮箱凭据和数据库操作留在后端。

1. **核对服务器现状**：确认企微通道、本项目插件是否已实际加载；确认OpenClaw/API/所选PG可达的私网网络。沿用2026.9.5，不覆盖整个OpenClaw配置。现有智能表格客户尚未进入PG时，需先核对/建立客户及联系人的关联和归属，新邮件服务不能直接用智能表格替代PG目标表。
2. **准备后端与业务库**：发布本批API源码和插件产物，核对现有表列与权限三表，按需执行schema_only，再在备份的联调库应用新版016；配置两人的agent_users、客户归属、crm/ai_crm own权限及本人mail资源权限。完整SQL迁移顺序不能靠批量执行历史脚本替代。
3. **连通插件**：在现有OpenClaw配置中合并plugins.entries["utide-crm-tools"].config，填写可达apiOrigin和只读桥接密钥路径。API与插件使用同一高强度桥接密钥，后端只信任已核实的私网来源。当前插件要求agentId=wecom-crm、wecom通道可信私聊及匹配会话；不能用普通网页聊天替代身份联调。配置细节见server-deployment.md与插件交付说明。
4. **开放个人绑定页**：在API之外启用mail-setup服务；使用独立HTTPS域名/入口只反代8011端口，设置MAIL_SETUP_PUBLIC_URL。api和mail-setup共享受保护.private持久卷，但不向OpenClaw挂载邮箱加密文件或解密密钥。两人分别私聊“配置我的邮箱”，本人在页面填写授权码和签名，选择历史范围。确认租户已启用IMAP及已发送副本保存。
5. **部署单一同步任务**：先手工执行一次run_mail_pilot --apply核对结果，再由唯一现有调度器每5—10分钟调用。独立脚本应在与API相同版本、同一DB/邮箱配置及.private卷的环境运行。不要为了邮箱任务启动全功能scheduler，不在OpenClaw再建一份重复扫描。
6. **两人种子测试后启用**：分别查看本人邮件、创建草稿、聊天改稿、原邮箱人工修改/发送、同步最终正文；交叉访问拒绝、重复确认无重复草稿、重启恢复均通过后再使用真实客户。接收入口保持唯一。

启用api/mail-setup时，按已核实拓扑使用现有Compose与覆盖文件；外部数据库示例的配置校验与启动命令为：

```sh
docker compose -f docker-compose.yml -f docker-compose.external-db.yml -f docker-compose.server-network.yml --profile mail config --quiet
docker compose -f docker-compose.yml -f docker-compose.external-db.yml -f docker-compose.server-network.yml --profile mail up -d --build --no-deps api mail-setup
```

以上以测试库、既有网络、正确.env/密钥已准备为前提，不创建外部PG、不执行迁移、不安装企微通道，也不自动配置HTTPS或定时任务。运行首次邮箱同步须已完成本人绑定：

```sh
docker compose -f docker-compose.yml -f docker-compose.external-db.yml -f docker-compose.server-network.yml exec -T api python -m scripts.run_mail_pilot --apply
```

当前没有服务器访问会话，也未读取现网完整配置，以上是待现场核验的步骤，不表示已在服务器执行。

## 最少配置示例

以下仅为合成例子；将UserID/邮箱替换为已核实的试验账号，不改字段语义：

```dotenv
UTIDE_MAIL_PILOT_USERS=dev-sales-a,dev-sales-b
UTIDE_MAIL_ACCOUNTS_JSON={"dev-sales-a":{"address":"a@example.test","password_env":"PILOT_A_PASSWORD","sent_folder":"Sent Messages","drafts_folder":"Drafts"},"dev-sales-b":{"address":"b@example.test","password_env":"PILOT_B_PASSWORD","sent_folder":"Sent Messages","drafts_folder":"Drafts"}}
```

映射最多两名启用者，保留原QiGang/WangRenYou映射兼容；不能把同一邮箱分配给两人。`password_env`仅为可信运维的配置引用，优先使用HTTPS页面保存的加密凭据，任何密码不得在聊天提交。更改邮箱地址后必须重新验证绑定。模型只拿到业务字段，不拿数据库密码、IMAP凭证或桥接密钥。

配置页支持选择首次同步近90天、近一年或全部历史。若邮箱验证/签名已保存、但数据库任务登记失败，页面会分别说明两个结果；管理员修复后在聊天请求同步即可，无需重新提交授权码。已有同步记录仍保留原范围和断点。

OpenClaw插件仍为六工具。重新构建、校验并安装包含mail_action的插件产物，配置apiOrigin/bridgeKeyPath沿用已验证的签名链路。发布时同时更新API与插件；旧内存邮箱命令对试验用户禁用，以免绕过新确认和台账。

## Agent调用约定

通过 `utide_agent_command` 的 `mail_action` 参数调用。不增加工具数量，不把模型传入的用户ID当身份。例子：

`mail_action` 与自由文本 `message` 必须分开提交，避免聊天修改被旧结构化正文覆盖；确认请求也不能夹带正文修改。产品资料接入另见 [产品快照方案](mail-products-design.md)，当前邮箱代码尚未包含产品引用功能。

```json
{"mail_action":{"action":"sync","days":90}}
{"mail_action":{"action":"status"}}
{"mail_action":{"action":"list","before_id":0}}
{"mail_action":{"action":"read","message_id":123}}
{"mail_action":{"action":"draft","target_kind":"lead","target_id":1,"to":"client@example.test","subject":"Sample request","body":"完整建议正文","reply_id":123}}
```

`days=0`表示首次扫描全部可用历史；初次请求保存范围，重复请求保留检查点，不自动扩大范围或重新全扫。扩大历史需维护者停单一worker、核对进度和范围后重置相关检查点，再只读对账，不删除已有邮件事实。

创建草稿返回完整收件人/主题/含本人签名正文、draft_id、10分钟确认token。Agent必须展示完整预览并等待真人明确确认；不能自己用工具结果确认。确认时单独调用：

```json
{"confirmation_token":"mp.服务返回的原token"}
```

token不能和修改正文同时提交。用户在确认前要求改内容时，先调用 `{"mail_action":{"action":"cancel","edit_id":"原draft_id"}}` 取消原待确认版本，再立即提交新版草稿请求。已领取或写入的版本不能用此方式取消，以免外部写入不明时重复执行。

已保存草稿需要聊天修改时，draft动作附 `edit_id=原draft_id`，其余目标、收件人、reply_id保持原值，只改subject/body。服务器再次确认客户权限，并检查邮箱原草稿仍存在且未被修改，支持UIDPLUS才进行精确替换；不支持时提示在邮箱手工修改。已经在邮箱修改/发送或结果不明的草稿不会被自动覆盖。历史草稿版本和结果留在数据库，不把创建成功标为发送成功。

先使用客户搜索/联系人工具取得本人的目标ID与邮箱，再生成草稿。已触达线索需基于真实收到的邮件reply_id回复，不能借首触达接口重发。未匹配邮件可以由本人查看，但需先在现有CRM中核验联系人/归属后再创建针对性草稿；不自动抢占他人客户。

## 后台同步

本期不启动全功能scheduler来做邮箱试验，避免顺带执行表格同步/情报采集。使用独立入口：

```sh
python -m scripts.run_mail_pilot
python -m scripts.run_mail_pilot --apply
```

第一条仅输出已配置试验UserID，不访问邮箱或业务数据库。第二条才连接已授权邮箱、读服务器邮件并写测试库。维护者可将第二条交给单一既有调度器每5—10分钟运行；每次每目录最多100封，下一轮继续，单账户有数据库锁防重入。该命令不调用SMTP、不写企微表格、不启动机器人、不做AI调用；一人邮箱失败不阻止另一人处理。

首次扫描默认建议近90天，也可选全历史；同时读INBOX和配置的已发送目录。当前不自动发现归档/子目录，不抓附件；超过2MB邮件先存头部，正文明确提示到邮箱查看。普通正文最多显示40000字符，HTML仅转纯文本，不加载图片/脚本。

每个账户/目录保存UIDVALIDITY与UID检查点。批次邮件和检查点同事务提交；获取失败不越过该批。UIDVALIDITY变化时重新对账，旧记录保留，逻辑内容去重用于统计。不会从个人电脑本地文件恢复已经不在服务器的邮件。已发送副本是观察到的发信证据，不等于确认送达。

历史回填只增加证据，不产生过期提醒；试验先在数据库写入到期时间，不自动给销售推送通知。现场查询后人工跟进。收件和发件关联按引用头及当前本人客户邮箱；无法匹配的邮件留待核验。最终发送正文实际存在customer_email_interactions.body_text，后端通过mail_pilot_messages兼容视图读取，草稿原文独立保留在mail_pilot_actions。

## 数据与验证

实际邮件复用customer_email_interactions；只新增mail_pilot_sync（每目录进度）和mail_pilot_actions（草稿确认/执行记录）两张实体表。mail_pilot_messages为兼容视图，不保存第二份邮件正文。原outreach_email_events仍是已关联线索四类事实，保持其CHECK和唯一键。客户阶段“有商机”等继续由销售确认，不凭模型或一封自动回复自行更新。

现有邮件表使用inbound/outbound、sender_email、recipient_emails TEXT[]、body_text、received_at/sent_at，写入沿用这些含义。视图转换成内部received/sent等字段，接口保持不变。新加actor_userid用于可信企微身份隔离，保留原salesperson_id BIGINT，不将整数强转为企微UserID。新增IMAP目录/UID、引用头、线索关联、逻辑去重和匹配状态字段；thread_id的现有含义未确认，不擅自重写。

历史正文、AI分析、处理状态、销售和客户关联均不自动改写。旧记录actor_userid为空，暂不向销售Agent展示，也不按邮箱或整数销售ID猜归属。首次IMAP扫描会建立带可信身份和UID的新观察记录，可能与旧未归属记录同时存在；后端统计只处理已归属记录。旧记录合并/补归属需要另行对账，不能把“复用表”理解成已自动接管所有历史记录。

```sh
python -m unittest discover -s tests -p 'test_mail_pilot*.py' -v
python scripts/check_dev.py
```

PG集成检查要求显式设置 `UTIDE_ALLOW_DB_TESTS=1`，数据库名称以 `_dev` 或 `_test` 结尾；测试创建独立schema及合成数据，完成后只清理该schema，绝不连接邮箱。未满足条件时跳过，不能算数据库验证通过。连接变量由维护者设置，推荐同时 `PYTHON_DOTENV_DISABLED=1`，不读项目生产.env。

双人实测：A/B分别查询、读本人邮件；交叉编号被拒绝；两人各生成/确认/修改一封测试草稿；重启API后仍可确认；重复确认无重复草稿；原邮箱修改冲突不覆盖；人工发送后同步最终正文；重复同步不重复计数；暂停邮箱授权后任务停止。首次只向内部种子邮箱人工发送。

回退：清空UTIDE_MAIL_PILOT_USERS、停用唯一同步周期任务，保留新表与未知结果；不要通过恢复旧无签名MCP或授予全资源权限回退。共享Gateway仍是受控试验环境，禁共享敏感记忆、跨会话访问、任意Shell/文件工具；独立实例隔离属于多人正式部署评估，不因两个Agent就认为已强隔离。

## 当前验收状态（2026-10-16）

适配用户提供的现有DDL后，邮箱服务及API离线检查29项通过；PG集成测试因未启用专用测试库跳过。集成测试已加入旧数据保留、两邮箱同Message-ID、缺失Message-ID和迁移重复执行等场景，但不能将跳过算通过。原草稿/签名配置测试及插件构建纳入统一检查。Docker命令已安装，但本次核对Docker引擎未运行；SQL初始化、真实IMAP和企微→OpenClaw→API链路尚未验收，未执行生产迁移或发送邮件。

在开发机启动Docker后，先按共同开发文档建立隔离库，再在开发API容器执行：

```sh
docker compose -f compose.dev.yml exec -e UTIDE_ALLOW_DB_TESTS=1 api python -m unittest discover -s tests -p 'test_mail_pilot_postgres.py' -v
```

该测试只创建临时schema和合成邮件，不接邮箱。已有开发数据卷不会重跑dev/init.sql；需先核对其表结构，不能通过清理生产卷来解决缺表问题。
