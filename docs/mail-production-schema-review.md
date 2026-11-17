# 正式数据库结构核对结果

<!-- docs-consolidated-20261026 -->
## 阅读边界与字段评估归入（2026-10-26）

下文结构表来自2026-10-20只读快照，“缺少”不是当前正式库仍缺少的结论。后续已发生邮件/权限等升级，不按旧缺项重复建表。执行迁移前重新确认目标库、结构、约束、版本及副本演练。

询盘字段评估的业务归属已归入[产品资料设计](mail-products-design.md)：产品主数据、资料许可、公司政策和单次询盘/报价分开。新增字段必须落实到明确的权威对象及DDL，不能为补齐邮件模板而扩表；不能把接口sender等别名直接当物理列。


2026-10-20，依据用户提供的完整只读预检 JSON。目标库为 `utide_crm`，`is_expected_database=true`、`transaction_read_only=on`，PostgreSQL 16.15。报告包含21个目标对象检查项及16个实际public对象；报告能正常解析。本次只整理结构差异，未修改服务器或数据库。

## 已确认的差异

| 范围 | 正式库实际情况 | 后续处理 |
|---|---|---|
| 人员 | 已有agent_users，字段支持现有身份读取 | 保留员工及角色；人员、映射和授权数据须另行核验，结构报告没有这些行数据 |
| 权限支持 | 缺user_resource_permissions、access_request_nonces、resource_access_audit | 受控新增权限、防重放和资源审计对象；已有agent_audit_log不能直接替代；不默认给全员授权 |
| 邮件正文 | 已有customer_email_interactions，包含正文和历史AI字段 | 扩展身份、目录、UID等列；保留原数据及BIGINT salesperson_id，不把它当作企微UserID |
| 邮件去重 | customer_email_interactions_message_id_key仍是全局Message-ID唯一约束 | 适配多邮箱及IMAP身份去重前核对旧写入程序，不能直接删约束后上线 |
| 邮件运行状态 | 缺mail_pilot_sync、mail_pilot_actions、mail_pilot_messages | 新增同步断点和草稿操作实体表，以及兼容查询视图；不新增第二份邮件正文表 |
| 业务线索 | 缺leads、lead_contacts、lead_conversions | 新增独立销售线索、线索联系人和转化映射；不以筛选结果表代替线索主表 |
| 旧筛选与事件 | 已有lead_screening_results；outreach_email_events.lead_id外键指向它 | 保留旧关联；新业务线索ID与旧筛选ID必须区分，不能只改外键指向 |
| 联系人 | contacts.customer_id非空且引用customers | 建议独立lead_contacts承载转客户之前的联系人，避免提前制造客户或破坏现有CRM外键 |
| 销售活动 | sales_activities.customer_id非空且引用customers；raw_text非空 | 线索阶段需明确活动存储/关联方案，不能直接复用现有客户活动写入而缺少客户ID |
| 归属字段 | customers、contacts、sales_activities均有salesperson_userid；agent_users有crm_salesperson_userid | 与现有权限代码对应；实际归属值、空值和调岗情况须独立核对，不能从字段存在推断数据完整 |
| 产品 | 未发现products，实际public对象清单也没有产品主表 | 产品快照及CRM字段映射后续接入，本报告不代表产品资料已可供AI查询 |
| 迁移版本 | 缺schema_migrations、alembic_version | 新发布需明确版本记录、并发锁及重复执行策略；缺这两个常见名称不等于证明服务器从未执行过迁移 |

目标检查项中9项存在、12项缺少；缺少是本次核对结果，不是SQL运行失败。以上表名描述当前库的事实，新增表及列的最终DDL尚未交付。

## 按此结构推进的方案

1. **先在测试库开发和演练。** 保留现有customers、contacts和筛选结果历史；新增独立业务线索与联系人，首次触达不提前创建customer。转化由销售确认明确需求或成交意向后触发，事务内建立客户/联系人映射，保留原线索及邮件历史，重复确认不能重复建客户。
2. **同步调整全部邮件目标路径。** 当前接口中的lead指筛选结果，涉及读取、归属、草稿、邮件匹配、状态和事件外键。新业务线索必须明确独立关联并兼容旧历史，不能只建leads表就宣称接入完成。
3. **查重和权限在后端执行。** 本人已有对象可复用，其他销售名下重复对象只返回最小冲突提示；未重复时按已授权流程登记本人线索，再生成正文建议，人工确认写入草稿。报告未启用表级RLS，现有代码主要依靠后端权限校验；新接口、后台任务和编号直接读取也必须覆盖归属检查。
4. **编制正式版本化迁移。** 在正式库副本演练补权限对象、扩展邮件对象、新增线索、创建视图和历史兼容。升级不清空原表，不猜旧邮件归属。需要备份及数据核对；回退不能假设简单删新表即可恢复新产生的业务数据。
5. **最后安排正式入口。** 用户确认正式使用另一个邮箱，nep测试邮箱可继续运行；但正式必须使用独立配置、私有存储和固定版本镜像。当前CRM插件仅有一个后端地址，需解决测试/正式入口路由后再切换，不能直接改原wecom-crm地址并认为开发不受影响。

等待时的查重、登记、资料读取、生成建议、等待审核及保存草稿，需按实际动作展示阶段；这属于后续业务实现，当前报告未增加相关事件。

## 发布前仍需核实

- 其他服务、定时脚本或外部集成是否依赖全局Message-ID唯一约束或ON CONFLICT(message_id)。本地当前app/scripts搜索未发现相关写法，不能据此保证服务器外部程序没有依赖。
- 正式人员、企微身份映射、资源授权、客户/联系人实际归属，以及旧邮件未归属数据的处理。结构报告没有业务行，不能据此确认这些数据已齐全。
- CRM各表源ID/字段及读取权限，由用户和后端工程师后续提供；不阻塞先完成线索代码和测试，但未完成前不声称CRM双向同步已上线。

**当前结论：只读预检资料已齐，可以继续迁移设计和测试开发；还不能直接把现有测试配置或sql/016_mail_pilot.sql应用到正式库。** 开发和正式隔离边界见[正式复用与线索范围](mail-production-leads-scope.md)。

## 正式库与测试库对齐清单（020 迁移编制依据）

对照对象是**测试库已验收的实现**（`sql/015_resource_permissions_schema_only.sql`、`sql/016_mail_pilot.sql`、`sql/018_sales_leads.sql`、`sql/019_mail_batches.sql`）与**正式库只读报告**。正式迁移已按本表编制为 `sql/020_mail_production_upgrade.sql`（可选放行部分为 `sql/021_message_id_constraint.sql`），执行入口 `scripts/migrate_mail_production.py`。

| 对象 | 测试库实现 | 正式库当前 | 020 处理 | 门槛与备注 |
|---|---|---|---|---|
| 权限/防重放/审计 | 015 schema-only：三张表 | 缺（exists=false） | 建表与索引 | **不写入任何人员或授权行**；授权另按最小权限单独执行 |
| 邮件正文扩展列 | 016 加 11 列 | 表已在，缺这些列 | 加列，保留原正文与 BIGINT salesperson_id | 运行器会核对 020 引用的既有列，缺失即拦；应用写入列只作提示 |
| 全局 Message-ID 唯一约束 | 016 直接 DROP | 仍在，是正式写入路径依赖 | **020 不动它** | 删约束单独放行在 021，须先确认无外部依赖 |
| 同步断点与草稿操作 | 016 两表 + 视图 | 缺 | 建 `mail_pilot_sync`、`mail_pilot_actions`、`mail_pilot_messages` 视图 | 不新增第二份邮件正文表 |
| 业务线索 | 018 三表 | 缺 | 建 `leads`、`lead_contacts`、`lead_conversions` | 与 `lead_screening_results` 严格分离，`screening_id`/`candidate_id` 唯一 |
| 事件表适配 | 018 放开 `lead_id`、加 `business_lead_id` | 有表，`lead_id` 非空 | 放开 NOT NULL、加 `business_lead_id` 与 `num_nonnulls=1` 约束 | 旧行 `lead_id` 均非空，约束校验可过 |
| 邮件批次 | 019 两表 | 缺 | 建 `mail_batches`、`mail_batch_items` | 保留 `(actor_userid,mailbox,file_hash,sheet)` 唯一 |
| 迁移版本记录 | 运行器建 `utide_mail_schema_versions` | 缺 | 020、021 各写一行版本与校验值 | 同名版本校验值不同即停止，已发布迁移不可改 |
| 人员与角色数据 | 015 含 cxw/QiGang/WangRenYou 的 INSERT | `agent_users` 已有 QiGang | **不写任何行** | 只给 QiGang 建 `crm` 与 `mail:qigang@utidebio.com` 的 read_own/write_own |

与测试版的四处刻意差异（不得被改回去）：

1. 所有对象与列都不带 `IF NOT EXISTS`，已存在同名对象或同名列直接报错；
2. 去掉 015 里的人员与授权 INSERT；
3. 去掉 016 里的全局 Message-ID 约束删除，改为 021 单独放行；
4. 迁移文件内硬校验 `current_database() = 'utide_crm'`，运行器另有 `_test/_dev` 拒绝与演练库后缀白名单。

### 仍需人工核实（不阻塞编制，阻塞切正式）

- 其他服务、定时脚本或外部集成是否依赖 `customer_email_interactions_message_id_key` 或 `ON CONFLICT(message_id)` —— 决定 021 能否放行。
- `agent_users.wecom_userid` 是否已有唯一约束 —— 运行器预检会拒绝缺失，需先单独核对人数与重复值。
- 应用写入列是否齐全：`customers.salesperson_name`、`customers.db_customer_code`、`contacts.db_contact_code`、`customer_email_interactions.response_status` 等。运行器预检把 020 直接引用的既有列列为**强制项**（缺失即停），把应用写入列列为**提示项**（写入报告 `app_write_columns_missing`，不阻塞迁移），因为后者属现有 CRM 结构，需在正式库上独立核对。
- 正式人员、企微身份映射、实际客户/联系人归属与旧邮件未归属行处理口径 —— 只读报告没有业务行，须另行核对，不重分配历史客户。

