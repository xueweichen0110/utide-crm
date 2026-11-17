# 邮箱模块交接清单（2026-10-16）

结论：已有可部署到隔离环境联调的两人邮箱流程代码，尚不能直接覆盖服务器后就宣布业务可用。没有在服务器执行安装、数据库迁移、邮箱连接或发信。当前主要后端改动仍未提交Git，单纯git pull不会取得这些未提交/未跟踪文件。

## 相对原有代码的变化

邮箱模块已归拢到`app/mail/`，包含pilot/store/sync/accounts/setup/setup_api六个模块及包入口。调用方、脚本、测试和Compose绑定服务入口已同步修改；旧六个文件移除。此整理不改变数据库表、私有凭据目录或业务流程。服务器需更新完整代码并重建镜像，绑定服务如运行也需随新版Compose重建。

原项目已具备企微/智能体入口、CRM API、签名和权限代码、个人邮箱配置页、IMAP写草稿脚本及只保存邮件头的回复监控。本轮复用它们，补充持久化确认、邮件正文回流、聊天改稿及两人试验入口，不另建智能体平台。

| 文件/模块 | 更新内容 |
|---|---|
| app/mail/pilot.py（新增） | 结构化邮箱动作；本人权限及客户校验；完整预览、10分钟持久化确认、一次执行；草稿创建和聊天改稿；未知写入结果不自动重试 |
| app/mail/store.py（新增） | 业务库读写、当前客户归属检查、草稿确认台账、同步登记、本人邮件查询、引用线程匹配 |
| app/mail/sync.py（新增） | IMAP收件/已发件正文采集；每目录UID断点；历史及增量；HTML转纯文本；大小限制；线索关联和本人统计 |
| scripts/run_mail_pilot.py（新增） | 单独执行两人邮箱同步；默认只预览配置，显式--apply才访问邮箱和数据库；不启动全功能scheduler |
| app/mail/accounts.py | 增加管理员配置的UserID/独立邮箱映射；限制本人凭据和邮箱使用；无其他人密码回落 |
| app/mail/setup.py、app/mail/setup_api.py | 复用个人绑定页；增加历史范围选择及首次同步登记；连接关闭修复；区分授权保存成功与同步登记失败 |
| app/api.py、app/agent/service.py | utide_agent_command增加mail_action分发；试验用户转持久化邮箱流程；拒绝确认夹带改稿或混合自由文本 |
| utide-crm-tools/src/index.ts及构建产物 | 保持六工具；邮箱状态/列表/读取/同步/草稿/取消参数。此部分已随用户此前38cbeb5提交，不等于邮箱后端已提交 |
| sql/016_mail_pilot.sql | 按用户提供DDL扩展customer_email_interactions；新增同步和确认两表；提供兼容视图 |
| sql/015_resource_permissions_schema_only.sql（新增） | 只建立权限/防重放/访问审计表，不植入旧管理员账号或自动授权 |
| tests/test_mail_pilot*.py、dev fixture及开发Compose | 模拟双用户和异常流程；专用PG集成测试；按实际邮件表DDL更新合成开发环境 |
| docs/mail-pilot.md | 绑定、配置、部署顺序、命令、回退和验收限制 |
| docs/mail-products-design.md、docs/mail-field-assessment.md | 产品/资料快照和邮件字段评估；目前是方案，不是已实现的产品自动引用功能 |

用户原有的归档、根目录脚本收敛、Docker/网络适配等改动保留，不归功于本轮邮箱开发。.gitignore中既有未提交变更未合并提交。

## 已实现的使用流程

1. 管理员预先配置最多两名试验用户、邮箱映射及资源权限。
2. 销售在企微发送“配置我的邮箱”，经可信身份与权限校验取得个人绑定链接。
3. 销售在专用HTTPS页填写本人授权码、签名和历史范围；验证后加密存到后端受保护目录，不把授权码放进模型上下文。
4. 唯一后台任务同步收件箱与已发送目录；首次按范围回填，后续按UID增量，每轮每目录最多100封。
5. OpenClaw查询本人已同步询盘、生成回复文案；后端不自行调用另一个模型产出正文。
6. 销售在聊天修改建议，查看完整收件人/主题/签名正文，确认后创建本人邮箱草稿。
7. 已保存草稿可通过聊天再次修改并重新确认；UIDPLUS和内容检查允许时精确替换，发现人工修改/移动/发送则拒绝覆盖。跨客户端并发仍须真实邮箱验收，不能声称跨系统原子替换。
8. 销售在原邮箱继续修改并人工发送，后台同步实际最终正文。草稿成功与发送成功分开记录。

重复确认不重复写草稿；APPEND结果不明时停止自动重试，提示人工核对。权限或客户归属变化时重新校验。

## 当前数据安排

| 对象 | 处理方式 |
|---|---|
| customer_email_interactions | 复用现有实体表，保存实际正文和收发记录，保留AI及业务处理字段 |
| mail_pilot_sync | 新增实体表：每人/邮箱/目录的范围、UID进度及异常 |
| mail_pilot_actions | 新增实体表：草稿版本、确认快照、执行状态和结果 |
| mail_pilot_messages | 兼容视图，无第二份正文存储；统一字段名供后端读取 |
| outreach_email_events | 保留已有线索事件表及其四分类/去重约束 |
| user_resource_permissions、access_request_nonces、resource_access_audit | 当前截图未见的后端权限、请求防重放和访问审计支撑表，按需建立 |

用户最新提供的agent_users DDL匹配后端：wecom_userid为主键，已有display_name、crm_salesperson_userid、role、is_active等列，无需为邮箱重新建立员工表。销售账号role可为sales，但role本身不会自动授予邮箱/CRM资源权限。

业务表salesperson_userid已由用户说明为企微UserID；目前明确提供DDL的是sales_activities。customers具体归属列仍待现场核对。agent_users.crm_salesperson_userid按实际企微UserID对应，不再造销售编号。邮件表的salesperson_id BIGINT保留，新actor_userid用于可信身份；旧邮件不自动猜测归属。

016不是纯新增表迁移：会允许空Message-ID，并移除原全局UNIQUE(message_id)，改用账号/邮箱/目录/UIDVALIDITY/UID幂等。须先检查其他程序是否依赖旧唯一键或ON CONFLICT(message_id)。不使用CASCADE，不删除旧数据。旧mail_pilot_messages实体表若存在，迁移主动停止，先对账。

旧邮件未归属记录不进入Agent查询；重新扫描产生的新观察记录可能与旧记录并存，不等于旧历史已自动合并。需要后续明确归属后再对账。

## 尚未实现或尚未验收

- 产品和产品资料的线上快照/自动引用：已核对Excel字段、邮件模板并写方案；尚未接入代码。
- 客户/联系人从企微CRM同步到PG：尚未完成现场核验和同步，不能将本次邮件同步当作CRM同步。
- 结构化AI意图、商机判断、每周策略优化报告：现有表里有相应字段，不代表程序已实现。
- 聊天直接发送、自动发送、新批量营销发送、到期主动提醒推送：本期未实现。现有旧批量写首触达草稿脚本保留，不等于新增批量发信。
- 当前只扫描INBOX与配置已发送目录，不自动扫所有归档目录，不抓附件；大于2MB只保存邮件头，普通正文展示限制40000字符。
- 共享Gateway仅用于受控两人试验，不代表面向互不信任用户的强多租户隔离。
- 真实PG迁移、IMAP草稿/同步、中文OpenClaw实际加载、企微双用户端到端链路：尚未验收。

## 验证证据

最近一轮统一检查成功，日志logs/mail-existing-table-check.log：29项邮箱/API离线测试通过，21项插件测试通过，TypeScript编译及插件构建/校验通过，既有权限/签名/通知/邮箱配置等检查通过。Compose配置静态检查通过。

PG集成1组因未启用专用*_dev/*_test数据库跳过，不能计为通过。已提供旧数据保留、跨用户同Message-ID、缺失Message-ID、重复同步和迁移重入等测试，但SQL和数据库行为仍须实际执行验证。本机Docker命令存在、引擎未运行，未借用生产数据库测试。独立只读审查未发现本轮适配的明确阻塞问题，已补其指出的跨邮箱测试盲点。

## 服务器启用前的顺序

1. 核对customers/contacts的列、主键和销售归属，确定企微→PG同步方向及原有程序依赖；agent_users已确认匹配。
2. 确认两名真实销售的UserID、姓名和邮箱，准备own范围权限与.env映射；不通过聊天提交授权码。
3. 备份后在隔离库验收schema-only权限迁移及新版016，执行受保护PG集成测试。
4. 发布完整后端及匹配插件；仅git pull当前已提交版本不足，需先形成包含全部新增文件的可审查提交或明确部署包。
5. 核对OpenClaw/API/PG网络、共享签名密钥只读挂载、可信来源CIDR及插件工具权限；不覆盖整个现网配置。
6. 启动API和个人邮箱配置服务，提供专用HTTPS绑定入口；每位销售自行绑定，确认IMAP及已发送副本保存。
7. 手工跑一次独立同步，再安排唯一周期任务；不启动全功能scheduler来代替邮箱同步。
8. 两人用内部种子邮箱完整跑通生成、确认、聊天改稿、邮箱修改/发送、最终正文回流、权限拒绝、重启恢复和重复执行测试，之后才引入真实客户。

当前可准备服务器联调，但不能将“上传源码/安装插件”视为“邮箱业务已可直接使用”。

服务器网络后续核实：Nginx/OpenClaw在root_default（172.19.0.0/16），PG在pg-network（172.18.0.0/16），项目为/root/utide-intel。新增server-dual-network覆盖文件，仅让新API/绑定服务双网连接；域名、HTTPS及实际启动交由后端工程师。具体信息和独立dev首次启动步骤已集中补入docs/mail-server-test-guide.md，开发环境细节见docs/development.md。
